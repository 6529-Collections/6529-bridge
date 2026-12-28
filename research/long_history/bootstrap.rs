//! Local, public deterministic fixtures for the long6529a devnet only.
//! This phase creates no blocks, proposals, RANDAO reveals or votes.
use crate::{devnet_chain as dc, evidence, network::NetworkParams};
use chain_block::genesis::roster;
use chain_exec::{
    daily::TdhDailyApply,
    tdh::{self, Lists},
};
use chain_node::{
    bls::KeysBls,
    engine::daily::{days, OwnDay},
    genesis,
};
use chain_tx::{
    consensus::{AuthKey, Authorization},
    hash::{hex, keccak256, B32, ZERO32},
    identities::IdentitiesFile,
    rules::{EthStart, DAY_MS},
    testing::Wallet,
};
use keys::bls::SecretKey;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};

pub const NAME: &str = "long6529a";
pub const LABEL: &str = "PUBLIC-TEST-ONLY/6529-chain-devnet-long6529a-1/native-fixture/v1";
pub const FIRST: u32 = 20_746;
pub const LAST: u32 = FIRST + 366;
pub const N: u32 = 6;
pub type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

pub fn chain_id() -> String {
    dc::chain_id(NAME, 1)
}
pub fn nid() -> B32 {
    dc::network_id(&chain_id())
}
pub fn lab_bls(i: u32) -> SecretKey {
    assert!(i < N);
    SecretKey::from_ikm(format!("{LABEL}/BLS/{i}").as_bytes()).expect("public synthetic derivation")
}
fn lab_wallet(i: u32) -> Wallet {
    assert!(i < N);
    Wallet::from_seed(format!("{LABEL}/wallet/{i}").as_bytes())
}
fn issue(i: u32, daily: &NetworkParams) -> Authorization {
    let signer = lab_bls(i);
    let w = lab_wallet(i);
    let wallet = w.address();
    let key = AuthKey {
        pubkey: signer.public_key().to_bytes(),
        share: 1,
        pop: signer
            .sign_chain_pop(&nid(), &keys::Address(wallet))
            .to_bytes(),
    };
    let mut auth = Authorization {
        wallet,
        principal: ZERO32,
        auth_version: 1,
        ref_block_number: 0,
        ref_block_hash: ZERO32,
        machine_group: ZERO32,
        keys: vec![key],
        limited_key: None,
        wallet_signature: [0; 65],
    };
    auth.wallet_signature = w.sign(&auth.digest(&nid(), &daily.registry_domain));
    auth
}
fn cutoff(day: u32) -> B32 {
    keccak256(format!("{LABEL}/synthetic-cutoff/{day}").as_bytes())
}
fn day_input(day: u32, lists: &Lists) -> OwnDay {
    let boundary = u64::from(day) * 86_400;
    let item = TdhDailyApply {
        cycle_day: day,
        boundary,
        tdh_rule_id: keccak256(format!("{LABEL}/equal-weight-days").as_bytes()),
        cutoff_number: u64::from(day),
        cutoff_hash: cutoff(day),
        cutoff_timestamp: boundary - 1,
        wallet_root: tdh::wallet_root(&lists.leaves),
        wallet_count: N,
        identity_count: N,
        total_tdh: N.into(),
        token_root: days::token_root(&[]),
        changes_root: tdh::changes_root(&[]),
        pairs_root: tdh::pairs_root(&[]),
        actors_root: tdh::actors_root(&[]),
        ..Default::default()
    };
    OwnDay {
        item,
        lists: lists.clone(),
    }
}

fn release() -> Result<(Vec<u8>, Vec<u8>, Vec<u8>)> {
    let network = nid();
    let cycle = 576;
    let rules = dc::clock_rules(network, cycle, Some(2_000), FIRST)?;
    let rules = dc::rule_v3::launch(&rules)?;
    assert_eq!(rules.slot_ms, 300_000);
    let (schedule, _) = dc::schedule(&rules, FIRST - 1)?;
    let cutovers: Vec<_> = (2..=18).map(|v| (v, v - 1)).collect();
    let mock = dc::EthDevnet {
        start: EthStart {
            number: u64::from(FIRST - 1),
            hash: cutoff(FIRST - 1),
            timestamp: u64::from(FIRST - 1) * 86_400 - 1,
        },
        chain_id: 652901,
        set: Vec::new(),
    };
    let file = dc::release_schedule_with(&schedule, network, &cutovers, cycle, Some(&mock))?;
    // Explicitly empty import. Validator wallets stay unbound.
    let mut identities = IdentitiesFile::default();
    identities.header.tdh_day = FIRST + 4;
    identities.header.freeze_block = u64::from(FIRST + 4);
    identities.header.freeze_block_hash = cutoff(FIRST + 4);
    identities.header.freeze_ms = u64::from(FIRST + 4) * DAY_MS;
    let ids = identities.with_counts().encode();
    let release = dc::with_import_file(file.as_deref(), &ids, network)?;
    Ok((schedule, release, ids))
}

fn sha256(data: &[u8]) -> String {
    hex(&Sha256::digest(data))
}
fn save(path: &Path, v: &Value) -> Result<()> {
    let mut data = serde_json::to_vec_pretty(v)?;
    data.push(b'\n');
    fs::write(path, &data)?;
    Ok(())
}

pub fn produce(root: &Path) -> Result<()> {
    let out = root.join("public");
    let stage = root.join("bootstrap-new");
    if out.exists() || stage.exists() {
        return Err("refuse to replace existing output".into());
    }
    let network = nid();
    let daily = NetworkParams::devnet(NAME)?;
    assert_ne!(network, daily.network_id);
    let (schedule, release, ids) = release()?;
    let bls = KeysBls::new();
    let wallets: Vec<_> = (0..N).map(|i| lab_wallet(i).address()).collect();
    let initial = dc::wallet_list(FIRST - 1, &wallets);
    let auth: Vec<_> = (0..N).map(|i| issue(i, &daily)).collect();
    let made = roster(
        &network,
        &daily.registry_domain,
        &schedule,
        &auth,
        &initial,
        &bls,
    )
    .map_err(|e| format!("test roster rejected {e:?}"))?;
    assert_eq!(made.file.accounts.len(), N as usize);
    let dir = stage.join("genesis");
    fs::create_dir(&stage)?;
    fs::create_dir(&dir)?;
    fs::create_dir(stage.join("rows"))?;
    fs::create_dir(stage.join("days"))?;
    fs::write(dir.join("network-id"), format!("{}\n", hex(&network)))?;
    fs::write(dir.join("roster"), &made.bytes)?;
    fs::write(dir.join("schedule"), &schedule)?;
    fs::write(dir.join("release-schedule"), &release)?;
    fs::write(dir.join("identities"), &ids)?;
    let g = genesis::load_dir(&dir, &daily.network_id, &daily.registry_domain, &bls)
        .map_err(|e| format!("test genesis rejected {e:?}"))?;
    assert_eq!(g.schedule.entries().len(), 18);
    assert_eq!(g.anchor.roster.entries.len(), N as usize);
    assert_eq!(g.schedule.index_at(367 * 288), Some(17));
    assert_eq!(
        g.schedule.entries(),
        genesis::run_schedule(&g, &release)
            .map_err(|e| format!("{e:?}"))?
            .entries()
    );
    for (i, e) in g.schedule.entries().iter().enumerate() {
        let v = g.schedule.rules_at(e.activation_slot).unwrap();
        assert_eq!((i + 1) as u32, e.rule_version);
        assert_eq!(e.activation_slot, 288 * i as u64);
        assert_eq!(v.active_window_ms, DAY_MS);
        assert_eq!(v.lease_ms, 7 * DAY_MS);
        assert_eq!(v.roster_fix_ms, 79_200_000);
        assert_eq!(v.backup_delay(), if i < 3 { 0 } else { 105_000 });
    }
    let lists = Lists {
        leaves: initial.leaves,
        ..Default::default()
    };
    let mut days_hash = Sha256::new();
    for day in FIRST..=LAST {
        let own = day_input(day, &lists);
        let bytes = days::encode(&own);
        assert_eq!(days::decode(&bytes).as_ref(), Some(&own));
        days_hash.update(day.to_be_bytes());
        days_hash.update((bytes.len() as u64).to_be_bytes());
        days_hash.update(&bytes);
        fs::write(stage.join(format!("days/{day}.bin")), bytes)?;
    }
    let mut pin = json!({
        "name":NAME,"chainId":chain_id(),"network":hex(&network),"dailyNetwork":hex(&daily.network_id),
        "registryDomain":hex(&daily.registry_domain),"genesisRoot":hex(&g.anchor.root),
        "releaseSha256":sha256(&release),"scheduleSha256":sha256(&schedule),
        "rosterSha256":sha256(&made.bytes),"identitiesSha256":sha256(&ids),
        "daysSha256":hex(&days_hash.finalize()),"slotMs":300000,"tdhFromSlot":null,
        "firstDay":FIRST,"lastDay":LAST,"wallets":wallets.iter().map(|x|hex(x)).collect::<Vec<_>>(),
        "testOnly":true,"syntheticEthereumChainId":652901,"derivation":LABEL,
    });
    let profile = evidence::release_profile(&g, &pin)?;
    save(&stage.join("rows/profile.json"), &profile)?;
    pin["profileSha256"] = json!(sha256(&fs::read(stage.join("rows/profile.json"))?));
    save(&stage.join("BOOTSTRAP.json"), &pin)?;
    fs::rename(&stage, &out)?;
    println!(
        "{} anchor={} release={} days={}",
        NAME, pin["genesisRoot"], pin["releaseSha256"], pin["daysSha256"]
    );
    Ok(())
}

pub fn verify(root: &Path) -> Result<()> {
    let out = root.join("public");
    let raw = fs::read(out.join("BOOTSTRAP.json"))?;
    let pin: Value = serde_json::from_slice(&raw)?;
    if pin["name"] != NAME || pin["testOnly"] != true || pin["derivation"] != LABEL {
        return Err("wrong lab fixture".into());
    }
    let g = crate::native_history::profile_genesis(&out, &pin, 300_000)?;
    let (_, d) = crate::native_history::load_days(&out, &pin)?;
    assert!(d.into_iter().eq(FIRST..=LAST));
    let profile = fs::read(out.join("rows/profile.json"))?;
    assert_eq!(sha256(&profile), pin["profileSha256"]);
    assert_eq!(
        serde_json::from_slice::<Value>(&profile)?,
        evidence::release_profile(&g, &pin)?
    );
    assert_eq!(g.network_id(), &nid());
    for day in 0..=366 {
        let v = g.schedule.rules_at(day * 288).ok_or("missing day rules")?;
        assert_eq!(v.version, u32::try_from((day + 1).min(18))?);
    }
    println!(
        "Verified {} day inputs, network, release, genesis and profile. BOOTSTRAP sha256={}",
        LAST - FIRST + 1,
        sha256(&raw)
    );
    Ok(())
}
