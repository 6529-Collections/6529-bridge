//! Offline reader for named synthetic six-seat networks. Use the exact roster
//! and grants already checked by each local Validator with verify cert --full.
//! This reader checks their encodings and signatures. It cannot authenticate
//! the original roster, derive voting power, verify Ethereum reference blocks
//! or establish finality. The certificate's flags are unsigned.

use blst::min_pk::{PublicKey, Signature};
use keys::digests::{key_id, vote_digest};
use keys::hex::encode0x as hex;
use protocol::ce::{Reader, TopLevel};
use protocol::certificate::{verify_with_peer_roster, Level};
use protocol::grants::{validate_grant, GrantBook, WalletGrant};
use protocol::messages::{flags, Certificate, Grant, Roster};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;
use std::error::Error;
use std::fs;
use std::io::Read;
use std::path::Path;

type Result<T> = std::result::Result<T, Box<dyn Error>>;

fn bounded(path: &Path) -> Result<Vec<u8>> {
    const MAX: u64 = 16384;
    let mut data = Vec::new();
    fs::File::open(path)?.take(MAX + 1).read_to_end(&mut data)?;
    if data.len() > MAX as usize {
        return Err("input exceeds the six-seat trial limit".into());
    }
    Ok(data)
}

fn exported(dir: &Path, prefix: &str) -> Result<Vec<u8>> {
    let mut file = None;
    for entry in fs::read_dir(dir)? {
        let entry = entry?;
        let name = entry.file_name();
        let Some(s) = name.to_str() else { continue };
        if s.starts_with(prefix) && s.ends_with(".ce") {
            if file.is_some() || !entry.file_type()?.is_file() {
                return Err("expected one exported file per type".into());
            }
            file = Some(entry.path());
        }
    }
    bounded(&file.ok_or("missing export")?)
}

// The node's grants book v1. Only six direct, distinct, one-key test grants.
fn grants(data: &[u8]) -> Result<GrantBook> {
    let domain = commit::network::registry_domain("6529-validator-devnet");
    let mut r = Reader::new(data);
    if r.u8()? != 1 || r.u32()? != 6 {
        return Err("expected the devnet grants book".into());
    }
    let mut book = GrantBook::new();
    let mut seen = BTreeSet::new();
    for _ in 0..6 {
        let grant = Grant::decode(r.bytes(2048, "devnet grant")?)?;
        if grant.keys.len() != 1 || !seen.insert(grant.account) {
            return Err("expected six distinct single-key grants".into());
        }
        // As with verify cert, the grant's reference block is assumed here.
        if !book.insert(validate_grant(&grant, &domain, true)?) {
            return Err("duplicate grant".into());
        }
    }
    r.finish()?;
    Ok(book)
}

fn extract(dir: &Path, sample: &Value, chain: &str) -> Result<Value> {
    let cert = Certificate::decode(&exported(dir, "certificate-")?)?;
    let roster = Roster::decode(&exported(dir, "roster-")?)?;
    let book = grants(&exported(dir, "grants-")?)?;
    // Match node_api::NetworkParams::devnet, never infer a network from an export.
    let genesis = keys::keccak256(format!("{chain} no genesis").as_bytes());
    let network = commit::network::network_id(chain, &genesis);
    let [group] = cert.groups.as_slice() else {
        return Err("expected a single source class".into());
    };
    if cert.flags != flags::FINAL || !cert.excluded_accounts.is_empty() || roster.entries.len() != 6 {
        return Err("unexpected certificate profile".into());
    }
    let verified = verify_with_peer_roster(&cert, &roster, &book, &network)?;
    if verified.level != Level::Strong
        || verified.signers.len() != 6
        || verified.signing_accounts != 6
        || verified.signed_weight != cert.w
        || group.weight != cert.w
    {
        return Err("expected six accounts with the entire roster weight".into());
    }
    let h = &cert.header;
    let mut entries = Vec::new();
    let mut seats = Vec::new();
    for (index, entry) in roster.entries.iter().enumerate() {
        let grant = book.get(&entry.grant_hash).ok_or("wrong grant hash")?;
        // One synthetic wallet per identity on this test network.
        let active = book.grant_for_wallet(&grant.wallet(), h.cutoff_number);
        if !matches!(active, WalletGrant::Grant(g) if g.grant_hash() == entry.grant_hash)
            || entry.cid != commit::tdh::cid(&[grant.wallet()])?
            || grant.proven_key(&entry.key_id) != Some(entry.pubkey)
            || entry.key_id != verified.signers[index]
            || key_id(entry.pubkey.as_bytes()) != entry.key_id
        {
            return Err("unmatched roster entry".into());
        }
        let key = PublicKey::key_validate(entry.pubkey.as_bytes()).map_err(|_| "invalid public key")?;
        let affine = key.serialize();
        if PublicKey::key_validate(&affine).map_err(|_| "invalid affine key")?.compress() != entry.pubkey.to_bytes() {
            return Err("key encoding did not round trip".into());
        }
        entries.push(json!({
            "keyId": hex(&entry.key_id), "pubkey": hex(entry.pubkey.as_bytes()), "uncompressed": hex(&affine),
            "weight": entry.weight, "cid": hex(&entry.cid), "grantHash": hex(&entry.grant_hash)
        }));
        seats.push((keys::hex::encode(&Sha256::digest(entry.key_id)), entry.weight));
    }
    seats.sort_unstable();
    let digest = vote_digest(&network, cert.cycle_day, &verified.cycle_root, group.source_class);
    let sig = Signature::sig_validate(group.aggregate.as_bytes(), true).map_err(|_| "invalid aggregate")?;
    let affine = sig.serialize();
    if Signature::sig_validate(&affine, true).map_err(|_| "invalid affine signature")?.compress()
        != group.aggregate.to_bytes()
    {
        return Err("signature encoding did not round trip".into());
    }
    let result = json!({
        "network": hex(&network), "day": cert.cycle_day, "root": hex(&verified.cycle_root),
        "basis": hex(&cert.weight_basis), "roster": hex(&verified.roster_root), "total": cert.w,
        "sourceClass": group.source_class.code(), "digest": hex(&digest),
        "aggregate": hex(group.aggregate.as_bytes()), "uncompressed": hex(&affine), "entries": entries,
        "boundary": h.boundary, "tdhRuleId": hex(&h.tdh_rule_id), "cutoff": h.cutoff_number,
        "block": hex(&h.cutoff_hash), "cutoffTime": h.cutoff_timestamp, "walletRoot": hex(&h.wallet_root),
        "walletCount": h.wallet_count, "identityCount": h.identity_count, "tdh": h.total_tdh,
        "tokenRoot": hex(&h.token_root), "tokenCount": h.token_count,
    });
    for field in
        ["network", "day", "root", "basis", "roster", "total", "boundary", "cutoff", "block", "walletRoot", "tdh"]
    {
        if result[field] != sample[field] {
            return Err(format!("different local observation at {field}").into());
        }
    }
    if sample["seats"] != json!(seats) {
        return Err("different local signer weights".into());
    }
    Ok(result)
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let (directory, daily, chain) = match args.as_slice() {
        [directory, daily] => (directory, daily, "6529-validator-devnet-trial18"),
        [directory, daily, flag] if flag == "--candidate" => (directory, daily, "6529-validator-devnet-proofcandidate"),
        _ => return Err("usage: daily_cert CERT_DIRECTORY DAILY_JSON [--candidate]".into()),
    };
    let sample: Value = serde_json::from_slice(&bounded(Path::new(daily))?)?;
    println!("{}", extract(Path::new(directory), &sample, chain)?);
    Ok(())
}
