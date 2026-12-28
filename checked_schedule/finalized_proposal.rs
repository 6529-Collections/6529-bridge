//! Offline proposal checks for the six-key synthetic trials. The caller
//! supplies the chain network ID and the public key map independently.
//! No block body, roster, vote history or checkpoint authority is inferred.

use blst::min_pk::{PublicKey, Signature};
use chain_block::bls::{verify_one, Bls, Counted};
use chain_block::finalized::Record;
use chain_node::bls::KeysBls;
use chain_tx::block::{HEADER_FIXED_LEN, RESOURCE_LEN};
use chain_tx::consensus::validator_key_id;
use chain_tx::hash::B32;
use chain_tx::rules::MAX_FEE_RESOURCES;
use keys::hex::{decode_fixed, encode0x};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::error::Error;
use std::fs;
use std::io::Read;
use std::path::Path;

type Result<T> = std::result::Result<T, Box<dyn Error>>;
const KEY_COUNT: usize = 6;
// Checkpoint prefix, SignedBlockHeader v1 with the largest resource list,
// and the eighteen StateCommitment v2 words.
const MAX_RECORD: usize = 48 + HEADER_FIXED_LEN + 4 + RESOURCE_LEN * MAX_FEE_RESOURCES + 96 + 18 * 32;

fn bounded(path: &Path, limit: usize) -> Result<Vec<u8>> {
    if !fs::symlink_metadata(path)?.is_file() {
        return Err("expected a regular input file".into());
    }
    let mut data = Vec::new();
    fs::File::open(path)?.take(limit as u64 + 1).read_to_end(&mut data)?;
    if data.len() > limit {
        return Err("oversized input".into());
    }
    Ok(data)
}

fn field<const N: usize>(value: &Value) -> Result<[u8; N]> {
    let hex = value.as_str().ok_or("expected a hex string")?;
    if !hex.starts_with("0x") || hex.len() != 2 + 2 * N {
        return Err("expected a fixed-width 0x field".into());
    }
    Ok(decode_fixed(hex)?)
}

struct Public {
    network: B32,
    keys: BTreeMap<B32, [u8; 48]>,
}

impl Public {
    fn load(path: &Path, bls: &KeysBls) -> Result<Self> {
        let value: Value = serde_json::from_slice(&bounded(path, 16 * 1024)?)?;
        let network = field(&value["network_id"])?;
        let rows = value["keys"].as_array().ok_or("expected a public key list")?;
        if value.as_object().is_none_or(|m| m.len() != 2) || rows.len() != KEY_COUNT {
            return Err("expected a network ID and six public keys".into());
        }
        let mut keys = BTreeMap::new();
        for row in rows {
            let id = field(&row["key_id"])?;
            let pk = field(&row["pubkey"])?;
            if row.as_object().is_none_or(|m| m.len() != 2) || !bls.decodes_pubkey(&pk) || validator_key_id(&pk) != id {
                return Err("invalid public key or key ID".into());
            }
            if keys.insert(id, pk).is_some() {
                return Err("duplicate key ID".into());
            }
        }
        Ok(Self { network, keys })
    }

    fn verify(&self, bytes: &[u8], bls: &KeysBls) -> Result<(Record, &[u8; 48])> {
        let record = Record::decode(bytes).ok_or("invalid finalized record")?;
        let h = &record.header;
        if h.network_id != self.network {
            return Err("wrong chain network".into());
        }
        let pk = self.keys.get(&h.proposer_key_id).ok_or("unknown proposer key ID")?;
        let digest = h.proposal_digest(&self.network);
        match verify_one(bls, &digest, pk, &h.signature) {
            Counted::Verifies => Ok((record, pk)),
            Counted::Fails => Err("proposal signature does not verify".into()),
            Counted::Undecodable => Err("invalid proposal signature encoding".into()),
        }
    }
}

// blst serialization, before any destination-specific padding or reordering.
fn points(public: &Path, path: &Path) -> Result<Value> {
    let bls = KeysBls::new();
    let public = Public::load(public, &bls)?;
    let (record, pk) = public.verify(&bounded(path, MAX_RECORD)?, &bls)?;
    let h = &record.header;
    let key_point = PublicKey::key_validate(pk).map_err(|_| "invalid public key")?.serialize();
    let sig_point = Signature::sig_validate(&h.signature, true).map_err(|_| "invalid signature")?.serialize();
    let key = PublicKey::key_validate(&key_point).map_err(|_| "invalid affine key")?;
    let sig = Signature::sig_validate(&sig_point, true).map_err(|_| "invalid affine signature")?;
    if key.compress() != *pk || sig.compress() != h.signature {
        return Err("proposal point encoding did not round trip".into());
    }
    Ok(json!({
        "root": encode0x(&record.root),
        "keyId": encode0x(&h.proposer_key_id),
        "pubkey": encode0x(pk),
        "keyPoint": encode0x(&key_point),
        "signature": encode0x(&h.signature),
        "signaturePoint": encode0x(&sig_point),
    }))
}

fn check(public: &Path, dir: &Path) -> Result<Value> {
    let bls = KeysBls::new();
    let public = Public::load(public, &bls)?;
    if !fs::symlink_metadata(dir)?.is_dir() {
        return Err("expected a record directory".into());
    }
    let mut paths = Vec::new();
    for entry in fs::read_dir(dir)? {
        let path = entry?.path();
        if path.extension().is_some_and(|ext| ext == "bin") {
            paths.push(path);
        }
    }
    if paths.is_empty() {
        return Err("no .bin records".into());
    }
    paths.sort_unstable();
    let mut rules = BTreeMap::<u32, usize>::new();
    let mut proposers = BTreeSet::new();
    let mut roots = BTreeSet::new();
    let mut hashes = Vec::new();
    let (mut low, mut high) = (u64::MAX, 0);
    for (i, path) in paths.iter().enumerate() {
        let bytes = bounded(path, MAX_RECORD)?;
        let (record, _) = public.verify(&bytes, &bls).map_err(|e| format!("record {}: {e}", i + 1))?;
        let h = &record.header;
        *rules.entry(h.rule_version).or_default() += 1;
        proposers.insert(h.proposer_key_id);
        roots.insert(record.root);
        low = low.min(h.height);
        high = high.max(h.height);
        hashes.push(Sha256::digest(&bytes));
    }
    // Independent of file names and enumeration order. Repeated exports
    // still count in the input fingerprint and file counts.
    hashes.sort_unstable();
    let mut batch = Sha256::new();
    for hash in &hashes {
        batch.update(hash);
    }
    hashes.dedup();
    Ok(json!({
        "validatorCommit": env!("CHECKED_VALIDATOR_COMMIT"),
        "networkId": encode0x(&public.network),
        "recordsVerified": paths.len(),
        "distinctRecords": hashes.len(),
        "distinctBlockRoots": roots.len(),
        "sortedRecordHashesSha256": encode0x(&batch.finalize()),
        "minHeight": low,
        "maxHeight": high,
        "recordsByRule": rules,
        "suppliedKeys": public.keys.len(),
        "distinctProposers": proposers.len(),
        "signature": "BLS12-381 block proposal",
        "rosterMembershipVerified": false,
        "ffgFinalityVerified": false,
        "scope": "The named public key signed each proposal on the supplied network. The checkpoint epoch is external to the signed header. No proposer eligibility, active roster, chain replay or finality checks."
    }))
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let result = match args.as_slice() {
        [public, dir] => check(Path::new(public), Path::new(dir))?,
        [public, flag, path] if flag == "--points" => points(Path::new(public), Path::new(path))?,
        _ => return Err("usage: finalized_proposal PUBLIC.json (RECORD_DIRECTORY | --points ONE.bin)".into()),
    };
    println!("{result}");
    Ok(())
}
