//! Offline, single-branch replay using an ordinary Validator driver and BLS.
//! The local clock models successive slot boundaries, not observed arrival times.
//! The selected genesis, full release schedule, synthetic daily data and
//! endpoint are inputs. This cannot decide between competing branches.
#[cfg(feature = "test-chain")]
compile_error!("build native_history without the test chain");

use chain_block::codec::Block;
use chain_node::{
    bls::KeysBls,
    driver::{
        clock::Time,
        inbox::{Caps, Peer, Pushed, Received},
        run::Pass,
        snapshot::{Run, Snapshot},
        Core, Ports, ScheduleClock,
    },
    engine::{
        daily::{days, GivenDays},
        tree::Held,
        Engine,
    },
    genesis::{self, Genesis},
    read::ports::finalized_record_command,
    store::mem::MemStore,
};
use chain_tx::{
    hash::{hex, keccak256, unhex32, B32},
    rules::DAY_MS,
    schedule::schedule_root,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    env,
    error::Error,
    fs,
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicU64, Ordering},
        mpsc, Arc,
    },
    time::Instant,
};

pub(crate) type Result<T> = std::result::Result<T, Box<dyn Error>>;
pub(crate) type Driver = Core<Engine<MemStore, Peer>>;

pub(crate) struct Clock(pub(crate) AtomicU64);
impl Time for Clock {
    fn now_ms(&self) -> u64 {
        self.0.load(Ordering::SeqCst)
    }
    fn may_sign(&self) -> bool {
        // Fork choice requires a trusted clock. This reader has no signing duties.
        true
    }
}

pub(crate) fn hash(pin: &Value, field: &str) -> Result<B32> {
    pin[field].as_str().and_then(unhex32).ok_or_else(|| format!("expected 32 bytes in {field}").into())
}

pub(crate) fn read_genesis(input: &Path, pin: &Value) -> Result<Genesis> {
    let name = pin["name"].as_str().ok_or("missing devnet name")?;
    if name.is_empty()
        || name.len() > 32
        || !name.bytes().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-')
    {
        return Err("invalid devnet name".into());
    }
    let dir = input.join("genesis");
    let release = fs::read(dir.join("release-schedule"))?;
    let digest: B32 = Sha256::digest(&release).into();
    if digest != hash(pin, "releaseSha256")? {
        return Err("release schedule differs from pin".into());
    }
    // NetworkParams::devnet, as used by the devnet initializer.
    let daily = format!("6529-validator-devnet-{name}");
    let daily_network = commit::network::network_id(&daily, &keccak256(format!("{daily} no genesis").as_bytes()));
    let domain = commit::network::registry_domain("6529-validator-devnet");
    let g = genesis::load_dir(&dir, &daily_network, &domain, &KeysBls::new())
        .map_err(|e| format!("genesis refused: {e}"))?;
    if g.anchor.root != hash(pin, "genesisRoot")? || fs::read(dir.join("release-schedule"))? != release {
        return Err("genesis anchor or release schedule differs from pin".into());
    }
    let entries = g.schedule.entries();
    if genesis::run_schedule(&g, &release).map_err(|e| format!("bad pinned release: {e:?}"))?.entries() != entries {
        return Err("loaded schedule differs from the pinned release".into());
    }
    if entries.is_empty() || entries.iter().any(|e| !(1..=18).contains(&e.rule_version)) {
        return Err("only rules 1 through 18 are in scope".into());
    }
    Ok(g)
}

/// The caller must select the faster protocol clock. Never infer it from
/// an input schedule, a candidate block, or a wall-clock multiplier.
pub(crate) fn clock_args(args: &[PathBuf]) -> Result<(u32, &[PathBuf])> {
    match args {
        [flag, ms, rest @ ..] if flag == Path::new("--slot-ms") => match ms.to_str() {
            Some("30000") => Ok((30_000, rest)),
            Some("300000") => Ok((300_000, rest)),
            _ => Err("expected --slot-ms 300000 or --slot-ms 30000".into()),
        },
        _ => Ok((300_000, args)),
    }
}

pub(crate) fn profile_genesis(input: &Path, pin: &Value, slot_ms: u32) -> Result<Genesis> {
    let g = read_genesis(input, pin)?;
    let s = &g.schedule;
    let (per_day, backup) = match slot_ms {
        300_000 => (288, 105_000),
        30_000 => (2880, 10_500),
        _ => return Err("unsupported protocol slot".into()),
    };
    if s.entries().len() != 18
        || g.activation_ms() != 20746 * DAY_MS
        || pin.get("slotMs").is_some_and(|ms| ms.as_u64() != Some(u64::from(slot_ms)))
    {
        return Err("unsupported activation, schedule length or clock pin".into());
    }
    for (i, e) in s.entries().iter().enumerate() {
        let slot = e.activation_slot;
        let v = s.rules_at(slot).ok_or("entry rules")?;
        if e.rule_version as usize != i + 1
            || slot != i as u64 * per_day
            || s.epoch(slot) != Some(i as u64 * (per_day / 8))
            || e.activation_time_ms != (20746 + i as u64) * DAY_MS
            || v.slot_ms != slot_ms
            || v.slots_per_epoch != 8
            || v.roster_fix_ms != 79_200_000
            || v.committee_cap != 200
            || v.max_committees_per_slot != 16
            || v.vote_inclusion_epochs != 2
            || v.active_window_ms != DAY_MS
            || v.lease_ms != 7 * DAY_MS
            || (v.min_vote_weight, v.cap_bps, v.cap_min_parties) != (0, 1999, 6)
            || (v.finality_num, v.finality_den, v.floor_num, v.floor_den) != (2, 3, 1, 2)
            || v.proposer_window() != if i >= 2 { 4 } else { 0 }
            || v.backup_delay() != if i >= 3 { backup } else { 0 }
            || (slot_ms == 30_000 && (v.block_send_ms, v.vote_deadline_ms) != (7500, 17_000))
        {
            return Err(format!("unsupported devnet parameters for entry {i}").into());
        }
    }
    Ok(g)
}

pub(crate) fn load_days(input: &Path, pin: &Value) -> Result<(GivenDays, BTreeSet<u32>)> {
    let mut days = GivenDays::new();
    let mut loaded = BTreeMap::new();
    for file in fs::read_dir(input.join("days"))? {
        let path = file?.path();
        if path.extension().and_then(|s| s.to_str()) != Some("bin") {
            continue;
        }
        let day: u32 = path.file_stem().and_then(|v| v.to_str()).ok_or("bad day filename")?.parse()?;
        let bytes = fs::read(&path)?;
        let own = days::decode(&bytes).ok_or_else(|| format!("invalid native TDH file at day {day}"))?;
        if own.item.cycle_day != day || loaded.insert(day, bytes).is_some() {
            return Err(format!("TDH file day mismatch or duplicate at day {day}").into());
        }
        days.give(day, own);
    }
    if !pin["daysSha256"].is_null() {
        let mut digest = Sha256::new();
        for (day, bytes) in &loaded {
            digest.update(day.to_be_bytes());
            digest.update((bytes.len() as u64).to_be_bytes());
            digest.update(bytes);
        }
        if hash(pin, "daysSha256")? != <B32>::from(digest.finalize()) {
            return Err("different synthetic TDH days".into());
        }
    }
    Ok((days, loaded.into_keys().collect()))
}

pub(crate) fn drain(d: &mut Driver) -> Result<Snapshot> {
    for _ in 0..64 {
        let pass = d.pass();
        let s = pass.snapshot;
        if s.run != Run::Running || !s.refusals.is_empty() {
            return Err(format!("driver stopped or refused a block: {:?} {:?}", s.run, s.refusals).into());
        }
        if !pass.again {
            return Ok(s);
        }
    }
    Err("driver failed to drain".into())
}

pub(crate) fn open(
    g: &Genesis,
    clock: &Arc<Clock>,
    days: &GivenDays,
    store: MemStore,
    switch: Option<u64>,
) -> Result<Driver> {
    let (mut engine, opened) =
        Engine::open(store, &g.anchor, g.schedule.clone(), Arc::new(KeysBls::new()), Arc::new(days.clone()), Peer::Own)
            .map_err(|e| format!("engine open failed: {e:?}"))?;
    if !opened.left.is_empty() || !opened.refused.is_empty() {
        return Err("engine did not replay its whole stored prefix".into());
    }
    if let Some(slot) = switch {
        engine.set_tdh_from(slot);
    }
    let slot_clock = ScheduleClock::new(Arc::new(g.schedule.clone())).map_err(|e| format!("schedule error {e:?}"))?;
    let mut driver =
        Core::new(engine, g.anchor.root, opened.into(), slot_clock, clock.clone(), Ports::default(), Caps::default());
    drain(&mut driver)?;
    Ok(driver)
}

pub(crate) fn read_port(driver: &mut Driver) -> Result<Option<Vec<u8>>> {
    let (send, receive) = mpsc::channel();
    let command = finalized_record_command::<MemStore>(Box::new(move |bytes| {
        let _ = send.send(bytes);
    }));
    if !matches!(driver.inboxes().api.push(Peer::Own, command), Pushed::Queued) {
        return Err("local read command not queued".into());
    }
    drain(driver)?;
    Ok(receive.try_recv()?)
}

// The optional evidence reader sees only blocks the native engine has applied
// and chosen as head. It cannot supply a signature, state change or verdict.
pub(crate) fn replay_with(
    g: &Genesis,
    input: &Path,
    pin: &Value,
    output: &Path,
    mut observe: impl FnMut(&Driver, &Held, &Block) -> Result<()>,
) -> Result<()> {
    let started = Instant::now();
    if output.exists() {
        return Err("use a new output directory".into());
    }
    let target = pin["height"].as_u64().filter(|n| *n > 0).ok_or("expected positive target height")?;
    let expected_head = hash(pin, "head")?;
    let switch = if pin["tdhFromSlot"].is_null() {
        None
    } else {
        Some(pin["tdhFromSlot"].as_u64().ok_or("expected integer tdhFromSlot")?)
    };
    let stock = g.schedule.rules_at(0).ok_or("missing activation rule")?.slot_ms == 30_000;
    if stock && target >= 18 * 2880 {
        return Err("height outside the 18-day synthetic profile".into());
    }
    let (days, loaded) = load_days(input, pin)?;
    let clock = Arc::new(Clock(AtomicU64::new(g.activation_ms())));
    let mut driver = open(g, &clock, &days, MemStore::new(), switch)?;
    if read_port(&mut driver)?.is_some() {
        return Err("unexpected record at genesis".into());
    }
    let mut tip = g.anchor.root;
    let mut last_slot = 0;
    let mut versions = BTreeMap::<u32, u64>::new();
    let mut history = String::new();
    let mut raw_records = BTreeMap::new();
    let mut transcript = Sha256::new();
    let mut votes = String::new();
    let mut distinct = BTreeSet::new();
    let mut prior = None;
    let mut count = 0;
    for height in 1..=target {
        let bytes = fs::read(input.join("blocks").join(format!("{height}.bin")))
            .map_err(|e| format!("missing block {height}: {e}"))?;
        transcript.update((bytes.len() as u64).to_be_bytes());
        transcript.update(&bytes);
        let block = Block::decode(&bytes).map_err(|e| format!("invalid encoding at height {height}: {e:?}"))?;
        let h = &block.header;
        if h.height != height || h.slot <= last_slot || h.parent_root != tip || block.encode() != bytes {
            return Err(format!("noncanonical or disconnected block at height {height}").into());
        }
        let version = h.rule_version;
        let slot = h.slot;
        if stock && slot >= 18 * 2880 {
            return Err("slot outside the 18-day synthetic profile".into());
        }
        let root = h.block_root();
        let seen = versions.entry(version).or_default();
        if *seen == 0 || height % 250 == 0 {
            eprintln!("height {height}, slot {slot}, rule {version}, elapsed {:.2}s", started.elapsed().as_secs_f64());
        }
        for tick in last_slot + 1..=slot {
            clock.0.store(g.schedule.slot_start_ms(tick).ok_or("slot outside schedule")?, Ordering::SeqCst);
            drain(&mut driver).map_err(|e| format!("tick {tick}: {e}"))?;
        }
        // The branch does not encode packet timing. Place the arrival late
        // in its own slot so backup proposals are eligible for processing.
        let ms = g.schedule.slot_start_ms(slot.checked_add(1).ok_or("slot overflow")?).ok_or("no next slot")? - 1;
        clock.0.store(ms, Ordering::SeqCst);
        let received = Received { bytes, received_ms: ms, ticket: None };
        if !matches!(driver.inboxes().blocks.push(Peer::Net("offline".into()), received), Pushed::Queued) {
            return Err(format!("could not queue block {height}").into());
        }
        let s = drain(&mut driver).map_err(|e| format!("height {height}, slot {slot}: {e}"))?;
        if driver.chain().tree().head() != root
            || driver.choice().and_then(|c| c.head()) != Some(root)
            || s.counts.checked != height
            || s.counts.kept != height
        {
            return Err(format!(
                "head mismatch at height {height} slot {slot}, counts {:?}, TDH waits {:?}, alerts {:?}",
                s.counts, s.tdh_waiting, s.alerts
            )
            .into());
        }
        *seen += 1;
        last_slot = slot;
        tip = root;
        let held = driver.chain().tree().get(&root).ok_or("accepted head absent from live tree")?;
        observe(&driver, held, &block)?;
        let ran = &held.applied.votes;
        let signers: BTreeSet<_> = ran.items.iter().flat_map(|item| item.keys.iter()).collect();
        votes.push_str(&json!({
            "height":height,"slot":slot,"rule":version,"root":hex(&root),
            "items":ran.items.len(),"keysPerItem":ran.items.iter().map(|v|v.keys.len()).collect::<Vec<_>>(),
            "distinctSigners":signers.len(),"firstInclusions":ran.first.len(),
            "ffgCount":ran.ffg.len(),"ffgWeight":ran.ffg.iter().map(|v|u128::from(v.weight)).sum::<u128>().to_string()
        }).to_string());
        votes.push('\n');
        let base = driver.chain().tree().base();
        let cp = held.checkpoints.finalized;
        if base.height > 0 && Some((cp.epoch, cp.root)) != prior {
            if let Some(r) = driver.chain().finalized_record().map_err(|e| format!("record {height}: {e:?}"))? {
                if r.root != base.root || r.header.height != base.height || cp.root != r.root || cp.epoch != r.epoch {
                    return Err("record disagrees with finalized base".into());
                }
                prior = Some((r.epoch, r.root));
                distinct.insert(r.root);
                count += 1;
                let encoded = r.encode();
                history.push_str(
                    &json!({"height": r.header.height,"slot": r.header.slot,"epoch":r.epoch,
                    "rule": r.header.rule_version, "root":hex(&r.root),"seenAtHeight":height,"seenAtSlot":slot,
                    "recordSha256": format!("{:x}", Sha256::digest(&encoded))})
                    .to_string(),
                );
                history.push('\n');
                if raw_records.insert(r.epoch, encoded).is_some() {
                    return Err("multiple checkpoints for one epoch".into());
                }
            }
        }
    }
    if tip != expected_head {
        return Err("last block differs from pinned head".into());
    }
    let history_hash: B32 = transcript.finalize().into();
    if history_hash != hash(pin, "historySha256")? {
        return Err("block history differs from pin".into());
    }
    let record = driver
        .chain()
        .finalized_record()
        .map_err(|e| format!("record error {e:?}"))?
        .ok_or("head has no realized finalized record")?;
    if !pin["finalizedRoot"].is_null() && record.root != hash(pin, "finalizedRoot")? {
        return Err("finalized root differs from pin".into());
    }
    let bytes = record.encode();
    if raw_records.get(&record.epoch) != Some(&bytes) {
        return Err("latest record missing from the observed history".into());
    }
    if !pin["finalizedHeight"].is_null() && pin["finalizedHeight"].as_u64() != Some(record.header.height) {
        return Err("finalized height differs from pin".into());
    }
    if !pin["finalizedEpoch"].is_null() && pin["finalizedEpoch"].as_u64() != Some(record.epoch) {
        return Err("finalized epoch differs from pin".into());
    }
    if !pin["recordSha256"].is_null() && hash(pin, "recordSha256")? != <B32>::from(Sha256::digest(&bytes)) {
        return Err("record differs from pin".into());
    }
    if read_port(&mut driver)?.as_deref() != Some(&bytes) {
        return Err("driver read disagrees with engine".into());
    }
    let store = driver.chain().store().fork();
    drop(driver);
    let mut resumed = open(g, &clock, &days, store, switch)?;
    if resumed.chain().tree().head() != tip || read_port(&mut resumed)?.as_deref() != Some(&bytes) {
        return Err("reopened memory store disagrees with replay".into());
    }
    let summary = json!({
        "network":hex(g.network_id()), "genesis":hex(&g.anchor.root),
        "scheduleRoot":hex(&schedule_root(g.schedule.entries())),
        "activatedRoot":hex(&schedule_root(g.schedule.activated(last_slot))),
        "height":target,"slot":last_slot,"head":hex(&tip),"blocksByRule":versions,
        "tdhDaysSupplied":loaded,"tdhFromSlot":resumed.chain().tdh_from(),
        "finalizedHeight":record.header.height,"finalizedSlot":record.header.slot,
        "finalizedRoot":hex(&record.root),"finalizedRule":record.header.rule_version,
        "finalizedEpoch":record.epoch,"recordBytes":bytes.len(),
        "recordSha256":format!("{:x}",Sha256::digest(&bytes)),
        "distinctFinalizedRoots":distinct.len(),"observedRecords":count,"readPortMatched":true,"reopenedMemoryStoreMatched":true,
        "elapsedMs":started.elapsed().as_millis()
    });
    fs::create_dir(output)?;
    let records = output.join("records");
    fs::create_dir(&records)?;
    for (epoch, encoded) in raw_records {
        fs::write(records.join(format!("{epoch}.bin")), encoded)?;
    }
    fs::write(output.join("record.bin"), &bytes)?;
    fs::write(output.join("records.jsonl"), history)?;
    fs::write(output.join("votes.jsonl"), votes)?;
    fs::write(output.join("summary.json"), serde_json::to_vec_pretty(&summary)?)?;
    println!("{summary}");
    Ok(())
}

#[allow(dead_code, reason = "native_evidence imports this module and supplies its own entry point")]
fn main() -> Result<()> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let (slot_ms, args) = clock_args(&args)?;
    let [input, pin, output] = args else {
        return Err("usage: native_history [--slot-ms MS] INPUT PIN.json NEW_OUTPUT_DIRECTORY".into());
    };
    let pin = serde_json::from_slice(&fs::read(pin)?)?;
    let g = profile_genesis(input, &pin, slot_ms)?;
    replay_with(&g, input, &pin, output, |_, _, _| Ok(()))
}
