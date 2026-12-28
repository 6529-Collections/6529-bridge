//! Export one branch from public synthetic genesis and closed block segments.
//! The caller chooses the anchor, target and tip. The native copy check binds
//! the raw body to the header. Native history replay must still verify each
//! signature and transition, derive voting weight and check finality.
#[cfg(any(feature = "test-chain", feature = "test-utils"))]
compile_error!("build native_extract without test features");

use chain_block::copy::match_bytes;
use chain_node::{
    bls::KeysBls,
    genesis::{self, Genesis},
    store::{disk::DiskStore, AnchorRecord, BlockInfo, Known, Store},
};
use chain_tx::hash::{hex, keccak256, unhex32, B32};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    env, fs,
    path::{Path, PathBuf},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn hash(pin: &Value, field: &str) -> Result<B32> {
    pin[field]
        .as_str()
        .and_then(unhex32)
        .ok_or_else(|| format!("invalid 32-byte {field}").into())
}

fn ordinary(path: &Path, directory: bool) -> Result<()> {
    let meta = fs::symlink_metadata(path)?;
    if !(if directory { meta.is_dir() } else { meta.is_file() }) || meta.is_symlink() {
        return Err("expected an ordinary snapshot entry".into());
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if meta.file_attributes() & 0x400 != 0 {
            return Err("expected a snapshot without reparse points".into());
        }
    }
    Ok(())
}

fn copy(source: &Path, dest: &Path, name: &str) -> Result<()> {
    let from = source.join(name);
    ordinary(&from, false)?;
    fs::copy(from, dest.join(name))?;
    Ok(())
}

fn read_genesis(source: &Path, dir: &Path, pin: &Value, bls: &KeysBls) -> Result<Genesis> {
    ordinary(source, true)?;
    fs::create_dir(dir)?;
    for name in ["network-id", "roster", "schedule", "release-schedule"] {
        copy(source, dir, name)?;
    }
    for entry in fs::read_dir(source)? {
        let name = entry?.file_name();
        let Some(file) = name.to_str() else { continue };
        if matches!(file, "reservations" | "left-out" | "identities" | "waves")
            || file
                .strip_prefix("handleFixes-")
                .is_some_and(|s| s.len() == 64 && unhex32(s).is_some())
        {
            copy(source, dir, file)?;
        }
    }
    let release: B32 = Sha256::digest(fs::read(dir.join("release-schedule"))?).into();
    if release != hash(pin, "releaseSha256")? {
        return Err("release schedule differs from pin".into());
    }
    let name = pin["name"].as_str().ok_or("missing devnet name")?;
    let daily = format!("6529-validator-devnet-{name}");
    let network = commit::network::network_id(&daily, &keccak256(format!("{daily} no genesis").as_bytes()));
    let domain = commit::network::registry_domain("6529-validator-devnet");
    let g = genesis::load_dir(dir, &network, &domain, bls).map_err(|e| format!("genesis refused: {e}"))?;
    if g.anchor.root != hash(pin, "genesisRoot")? {
        return Err("genesis differs from selected anchor".into());
    }
    if g.schedule.entries().iter().any(|e| !(1..=18).contains(&e.rule_version)) {
        return Err("only rule versions 1 through 18 are supported".into());
    }
    Ok(g)
}

// DiskStore::open can repair files and create an index. Give it only a
// disposable copy of the anchor and segments. No local fork-choice, finality
// marker, saved state or indexes participate in choosing this branch.
fn open_copy(source: &Path, dir: &Path, g: &Genesis) -> Result<DiskStore> {
    ordinary(source, true)?;
    fs::create_dir(dir)?;
    copy(source, dir, "anchor.bin")?;
    let segments = source.join("blocks");
    let dest = dir.join("blocks");
    ordinary(&segments, true)?;
    fs::create_dir(&dest)?;
    let mut days = BTreeSet::new();
    for entry in fs::read_dir(&segments)? {
        let name = entry?.file_name();
        let Some(file) = name.to_str() else { continue };
        let Some(number) = file.strip_suffix(".seg") else {
            continue;
        };
        let day: u32 = number.parse()?;
        if day.to_string() != number || !days.insert(day) {
            return Err("noncanonical or duplicate segment name".into());
        }
        copy(&segments, &dest, file)?;
    }
    if days.is_empty() {
        return Err("no block segments supplied".into());
    }
    let db = DiskStore::open(dir).map_err(|e| format!("open copied segments: {e:?}"))?;
    let report = db.opened();
    if !report.cut.is_empty()
        || !report.damaged_days.is_empty()
        || !report.damaged_logs.is_empty()
        || !report.removed.is_empty()
        || !report.ignored.is_empty()
    {
        return Err("segment damage or incomplete input".into());
    }
    let anchor = AnchorRecord {
        root: g.anchor.root,
        chain_activation_id: g.anchor.chain_activation_id,
        genesis_files_root: g.anchor.genesis_files_root,
    };
    if db.anchor() != Some(anchor) {
        return Err("store anchor and public genesis disagree".into());
    }
    for day in days {
        if db.is_sealed(day) {
            db.scrub(day).map_err(|e| format!("day {day} checksum: {e:?}"))?;
        }
    }
    Ok(db)
}

fn ancestry(db: &DiskStore, pin: &Value, anchor: B32) -> Result<Vec<BlockInfo>> {
    let target = pin["target"]["height"].as_u64().ok_or("missing target height")?;
    let end = pin["selected"]["height"].as_u64().ok_or("missing tip height")?;
    let root = hash(&pin["target"], "head")?;
    let mut current = hash(&pin["selected"], "head")?;
    if target == 0 || target > end {
        return Err("invalid target or tip height".into());
    }
    // Heights must be consecutive. Empty slots and skipped checkpoint exports
    // are permitted. Never infer ancestry from a slot or an epoch number.
    let mut chain = Vec::new();
    for i in (1..=end).rev() {
        let Some(Known::Valid(b)) = db.known(&current) else {
            return Err(format!("missing accepted block at height {i}").into());
        };
        if b.height != i || b.root != current || (i == target && b.root != root) {
            return Err(format!("wrong height or branch at {i}").into());
        }
        current = b.parent;
        chain.push(b);
    }
    if current != anchor {
        return Err("selected branch does not descend from genesis".into());
    }
    chain.reverse();
    Ok(chain)
}

fn endpoint(b: &BlockInfo, digest: &Sha256) -> Value {
    json!({"height":b.height,"slot":b.slot,"root":hex(&b.root),"parent":hex(&b.parent),
           "historySha256":hex(&digest.clone().finalize())})
}

fn extract(input: &Path, pin: &Value, scratch: &Path, output: &Path) -> Result<()> {
    ordinary(input, true)?;
    fs::create_dir(scratch)?;
    let bls = KeysBls::new();
    let g = read_genesis(&input.join("genesis"), &scratch.join("genesis"), &pin["target"], &bls)?;
    let db = open_copy(&input.join("store"), &scratch.join("store"), &g)?;
    let chain = ancestry(&db, pin, g.anchor.root)?;
    let blocks = output.join("blocks");
    fs::create_dir(output)?;
    fs::create_dir(&blocks)?;
    let mut digest = Sha256::new();
    let mut rules = BTreeMap::<u32, u64>::new();
    let mut size = 0u64;
    let mut last_slot = 0;
    let mut target = None;
    for b in &chain {
        let raw = db
            .block_bytes(&b.root)
            .map_err(|e| format!("read height {}: {e:?}", b.height))?
            .ok_or("missing block bytes")?;
        let matched = match_bytes(&raw, g.network_id(), &g.schedule, &bls)
            .map_err(|e| format!("copy check at height {}: {e:?}", b.height))?;
        let block = matched.block();
        let h = &block.header;
        let version = g.schedule.rules_at(h.slot).ok_or("slot outside the schedule")?.version;
        if h.slot <= last_slot
            || h.slot != b.slot
            || h.height != b.height
            || h.parent_root != b.parent
            || matched.root() != b.root
            || h.network_id != *g.network_id()
            || h.rule_version != version
            || block.encode() != raw
        {
            return Err(format!("block and signed header disagree at height {}", b.height).into());
        }
        last_slot = h.slot;
        *rules.entry(version).or_default() += 1;
        size += raw.len() as u64;
        digest.update((raw.len() as u64).to_be_bytes());
        digest.update(&raw);
        if pin["target"]["height"].as_u64() == Some(b.height) {
            target = Some(endpoint(b, &digest));
        }
        fs::write(blocks.join(format!("{}.bin", b.height)), raw)?;
    }
    let tip = chain.last().ok_or("empty branch")?;
    let summary = json!({
        "network": hex(g.network_id()), "anchor": hex(&g.anchor.root), "rules": rules, "bytes": size,
        "target": target.ok_or("missing target")?, "selected": endpoint(tip, &digest),
        "missedSlots": last_slot - tip.height,
    });
    fs::write(output.join("summary.json"), serde_json::to_vec_pretty(&summary)?)?;
    Ok(())
}

fn main() -> Result<()> {
    let paths: Vec<_> = env::args_os().skip(1).map(PathBuf::from).collect();
    let [input, pins, scratch, output] = paths.as_slice() else {
        return Err("usage: native_extract SNAPSHOT PINS.json NEW_SCRATCH NEW_OUTPUT".into());
    };
    extract(input, &serde_json::from_slice(&fs::read(pins)?)?, scratch, output)
}
