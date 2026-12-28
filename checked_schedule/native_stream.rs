#![recursion_limit = "256"]
//! Verify an untrusted series of canonical devnet block copies. Only a checkpoint
//! realized by the pinned native engine may advance the stable export. A moved
//! tentative suffix is rebuilt from genesis. No journal or cursor is trusted to
//! restore engine state. This follows one observed branch, without a signing key.
#[allow(dead_code, reason = "compact mode shares the standalone opening builder")]
mod compact_input;
#[allow(dead_code, reason = "the standalone exporters also have their own command line")]
mod native_evidence;
mod native_history;

use chain_block::codec::Block;
use chain_node::{
    driver::inbox::{Peer, Pushed, Received},
    engine::daily::GivenDays,
    genesis::Genesis,
    store::mem::MemStore,
};
use chain_tx::hash::{hex, B32};
use native_evidence::{release_profile, Export};
use native_history::{clock_args, drain, hash, load_days, open, profile_genesis, read_port, Clock, Driver, Result};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    env, fs,
    io::{ErrorKind, Read},
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc,
    },
    thread,
    time::{Duration, Instant},
};

fn load(p: &Path) -> Result<Option<Vec<u8>>> {
    match fs::read(p) {
        Ok(bytes) => Ok(Some(bytes)),
        Err(e) if e.kind() == ErrorKind::NotFound => Ok(None),
        Err(e) => Err(e.into()),
    }
}
// A Windows reader can briefly deny delete sharing. Retry only the rename
// of the already written sibling, never remove the destination to make room.
#[cfg(windows)]
fn rename_with_retry(
    mut rename: impl FnMut() -> std::io::Result<()>,
    mut wait: impl FnMut(Duration),
) -> std::io::Result<()> {
    for ms in [5, 10, 20, 40, 80, 160, 320] {
        match rename() {
            // ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION.
            Err(e) if matches!(e.raw_os_error(), Some(5 | 32 | 33)) => wait(Duration::from_millis(ms)),
            result => return result,
        }
    }
    rename()
}

fn replace(p: &Path, data: &[u8]) -> Result<()> {
    let tmp = p.with_extension("partial");
    fs::write(&tmp, data)?;
    #[cfg(windows)]
    rename_with_retry(|| fs::rename(&tmp, p), thread::sleep)?;
    #[cfg(not(windows))]
    fs::rename(tmp, p)?;
    Ok(())
}

fn immutable(p: &Path, data: &[u8], required: bool) -> Result<()> {
    match load(p)? {
        Some(bytes) if bytes == data => Ok(()),
        None if !required => replace(p, data),
        _ => Err(format!("prior export differs or missing: {}", p.display()).into()),
    }
}
fn number(v: &Value, key: &str) -> Result<u64> {
    v[key].as_u64().ok_or_else(|| format!("invalid {key}").into())
}

struct Record {
    height: u64,
    slot: u64,
    epoch: u64,
    root: B32,
    data: Vec<u8>,
    row: Value,
}
struct Replay {
    driver: Driver,
    clock: Arc<Clock>,
    export: Export,
    last_slot: u64,
    tip: B32,
    // Hash the exact bytes as well as checking the native parent links.
    copies: Vec<B32>,
    records: Vec<Record>,
    published_records: usize,
    pending: BTreeMap<String, (u64, Vec<u8>)>,
}
impl Replay {
    fn new(g: &Genesis, days: &GivenDays) -> Result<Self> {
        let clock = Arc::new(Clock(AtomicU64::new(g.activation_ms())));
        let mut driver = open(g, &clock, days, MemStore::new(), None)?;
        if driver.chain().tdh_from() != 0 || read_port(&mut driver)?.is_some() {
            return Err("unexpected initial engine state".into());
        }
        Ok(Self {
            driver,
            clock,
            export: Export::new(g)?,
            last_slot: 0,
            tip: g.anchor.root,
            copies: Vec::new(),
            records: Vec::new(),
            published_records: 0,
            pending: BTreeMap::new(),
        })
    }
    fn push(&mut self, g: &Genesis, bytes: Vec<u8>, mode: Mode) -> Result<()> {
        let height = self.copies.len() as u64 + 1;
        let block = Block::decode(&bytes).map_err(|e| format!("invalid encoding at {height}: {e:?}"))?;
        let h = &block.header;
        let slot = h.slot;
        if h.height != height || slot <= self.last_slot || h.parent_root != self.tip || block.encode() != bytes {
            return Err(format!("noncanonical or disconnected block at height {height}").into());
        }
        // The pilot is paced continuously. A gap beyond one entire devnet
        // day needs operator review before simulating that many clock ticks.
        let slot_ms = g.schedule.rules_at(0).ok_or("missing initial rule")?.slot_ms;
        if slot - self.last_slot > 86_400_000 / u64::from(slot_ms) || slot >= HEIGHT_BOUND {
            return Err("slot gap exceeds pilot limit".into());
        }
        let root = h.block_root();
        let digest: B32 = Sha256::digest(&bytes).into();
        let driver = &mut self.driver;
        for tick in self.last_slot + 1..=slot {
            self.clock.0.store(g.schedule.slot_start_ms(tick).ok_or("slot outside schedule")?, Ordering::SeqCst);
            drain(driver)?;
        }
        let ms = g.schedule.slot_start_ms(slot.checked_add(1).ok_or("slot overflow")?).ok_or("no next slot")? - 1;
        self.clock.0.store(ms, Ordering::SeqCst);
        let received = Received { bytes, received_ms: ms, ticket: None };
        if !matches!(driver.inboxes().blocks.push(Peer::Net("candidate".into()), received), Pushed::Queued) {
            return Err("block queue full".into());
        }
        let s = drain(driver)?;
        let tree = driver.chain().tree();
        if tree.head() != root
            || driver.choice().and_then(|c| c.head()) != Some(root)
            || s.counts.checked != height
            || s.counts.kept != height
        {
            return Err(format!("unaccepted block at height {height}, slot {slot}: {:?}", s.counts).into());
        }
        let held = tree.get(&root).ok_or("missing applied state")?;
        self.export.push(g, driver, held, &block)?;
        if mode == Mode::Compact {
            let mut openings = BTreeMap::new();
            compact_input::capture(g, driver, held, self.last_slot / 8, &mut openings)?;
            for (name, data) in openings {
                self.pending.insert(name, (height, data));
            }
        }
        let base = tree.base();
        let cp = held.checkpoints.finalized;
        if base.height > 0 && self.records.last().map(|r| (r.epoch, r.root)) != Some((cp.epoch, cp.root)) {
            if let Some(r) = driver.chain().finalized_record().map_err(|e| format!("record: {e:?}"))? {
                if r.root != base.root
                    || r.header.height != base.height
                    || cp.root != r.root
                    || cp.epoch != r.epoch
                    || self.records.last().is_some_and(|prev| prev.epoch >= r.epoch || prev.height > base.height)
                {
                    return Err("checkpoint inconsistent with native base".into());
                }
                let data = r.encode();
                let row = json!({"height":r.header.height,"slot":r.header.slot,"epoch":r.epoch,
                    "rule":r.header.rule_version,"root":hex(&r.root),"seenAtHeight":height,"seenAtSlot":slot,
                    "recordSha256":format!("{:x}",Sha256::digest(&data))});
                self.records.push(Record {
                    height: r.header.height,
                    slot: r.header.slot,
                    epoch: r.epoch,
                    root: r.root,
                    data,
                    row,
                });
            }
        }
        self.last_slot = slot;
        self.tip = root;
        self.copies.push(digest);
        Ok(())
    }
    fn check(&mut self, tip: &Value) -> Result<()> {
        let final_record = self.records.last().ok_or("candidate has no realized finalized record")?;
        if self.copies.len() as u64 != number(tip, "height")?
            || self.tip != hash(tip, "head")?
            || final_record.height != number(tip, "finalizedHeight")?
            || final_record.root != hash(tip, "finalizedRoot")?
            || read_port(&mut self.driver)?.as_deref() != Some(&final_record.data)
        {
            return Err("candidate declaration disagrees with native replay or read port".into());
        }
        Ok(())
    }
}

const SCHEMA: &str = "6529.compact-stream.v1";
const HEIGHT_BOUND: u64 = 18 * 2880;
const MAX_BLOCK: u64 = 4 * 1024 * 1024;

#[derive(Copy, Clone, PartialEq, Eq)]
enum Mode {
    Stable,
    Compact,
}

impl Mode {
    fn rows(self, output: &Path) -> PathBuf {
        match self {
            Self::Stable => output.to_owned(),
            Self::Compact => output.join("rows"),
        }
    }
    fn manifest(self) -> &'static str {
        match self {
            Self::Stable => "stable.json",
            Self::Compact => "tip.json",
        }
    }
}

struct Pins {
    mode: Mode,
    name: String,
    network: B32,
    genesis: B32,
    release: B32,
    profile: B32,
    days: B32,
    slot_ms: u32,
}

#[derive(Default)]
struct Published {
    height: u64,
    root: B32,
    epoch: u64,
    checksum: B32,
    selected: u64,
    selected_checksum: B32,
    publication: u64,
    branch: u64,
}

fn digest(data: &[u8]) -> B32 {
    Sha256::digest(data).into()
}

fn claim(output: &Path, pins: &Pins) -> Result<Published> {
    let owner = output.join("stream-owner.json");
    let identity = json!({"manifest":pins.mode.manifest(),"schema":SCHEMA,"name":pins.name,"network":hex(&pins.network),
        "genesis":hex(&pins.genesis),"releaseSha256":hex(&pins.release),"daysSha256":hex(&pins.days),
        "profileSha256":hex(&pins.profile),"slotMs":pins.slot_ms});
    let identity = serde_json::to_vec(&identity)?;
    if !owner.try_exists()? {
        for entry in fs::read_dir(output)? {
            if entry?.file_name() != "writer.lock" {
                return Err("choose a new directory exclusively for this stream".into());
            }
        }
    }
    immutable(&owner, &identity, false)?;
    let Some(bytes) = load(&output.join(pins.mode.manifest()))? else { return Ok(Published::default()) };
    let v: Value = serde_json::from_slice(&bytes)?;
    if pins.mode == Mode::Stable {
        if hash(&v, "genesis")? != pins.genesis
            || hash(&v, "network")? != pins.network
            || hash(&v, "daysSha256")? != pins.days
            || v["height"] != v["finalizedHeight"]
            || v["head"] != v["finalizedRoot"]
        {
            return Err("inconsistent prior stable manifest".into());
        }
        return Ok(Published {
            height: number(&v, "height")?,
            root: hash(&v, "head")?,
            epoch: number(&v, "finalizedEpoch")?,
            checksum: hash(&v, "historySha256")?,
            ..Published::default()
        });
    }
    if v["schema"] != SCHEMA
        || hash(&v, "genesis")? != pins.genesis
        || hash(&v, "network")? != pins.network
        || hash(&v, "daysSha256")? != pins.days
        || hash(&v, "profileSha256")? != pins.profile
        || hash(&v, "releaseSha256")? != pins.release
        || v["name"] != pins.name
        || number(&v, "slotMs")? != u64::from(pins.slot_ms)
    {
        return Err("prior compact manifest belongs to a different profile".into());
    }
    let p = Published {
        height: number(&v, "finalizedHeight")?,
        root: hash(&v, "finalizedRoot")?,
        epoch: number(&v, "finalizedEpoch")?,
        checksum: hash(&v, "finalizedHistorySha256")?,
        selected: number(&v, "height")?,
        selected_checksum: hash(&v, "historySha256")?,
        publication: number(&v, "publication")?,
        branch: number(&v, "branch")?,
    };
    if p.publication == 0 || p.height == 0 || p.height > p.selected || p.selected >= HEIGHT_BOUND {
        return Err("inconsistent prior manifest".into());
    }
    Ok(p)
}

struct Snapshot {
    blocks: Vec<Vec<u8>>,
    stable: B32,
    selected: B32,
    reset: bool,
    changed: bool,
}

impl Snapshot {
    fn read(input: &Path, tip: &Value, old: &Published, state: &Replay) -> Result<Self> {
        let end = number(tip, "height")?;
        let safe = number(tip, "finalizedHeight")?;
        if safe < old.height || safe == 0 || safe > end || end >= HEIGHT_BOUND {
            return Err("inconsistent or regressing tip".into());
        }
        let mut sum = Sha256::new();
        let mut stable = [0u8; 32];
        let mut blocks = Vec::with_capacity(end as usize);
        let mut reset = end < state.copies.len() as u64;
        let mut total = 0;
        let mut changed = end < old.selected;
        let dir = input.join("blocks");
        for h in 1..=end {
            let mut data = Vec::new();
            fs::File::open(dir.join(format!("{h}.bin")))
                .map_err(|e| format!("block {h}: {e}"))?
                .take(MAX_BLOCK + 1)
                .read_to_end(&mut data)?;
            total += data.len() as u64;
            if total > 256 * 1024 * 1024 {
                return Err("history exceeds synthetic pilot size limit".into());
            }
            if data.is_empty() || data.len() as u64 > MAX_BLOCK {
                return Err(format!("block size {h}").into());
            }
            sum.update((data.len() as u64).to_be_bytes());
            sum.update(&data);
            if h == safe {
                stable = sum.clone().finalize().into()
            }
            if h == old.height && B32::from(sum.clone().finalize()) != old.checksum {
                return Err("previous finalized prefix changed".into());
            }
            if h == old.selected && B32::from(sum.clone().finalize()) != old.selected_checksum {
                changed = true;
            }
            if let Some(prior) = state.copies.get(blocks.len()) {
                if *prior != digest(&data) {
                    if h <= old.height {
                        return Err("stable copy changed".into());
                    }
                    reset = true;
                }
            }
            blocks.push(data);
        }
        Ok(Self { blocks, stable, selected: sum.finalize().into(), reset, changed })
    }
}

fn write_row(path: &Path, data: &[u8], stable: bool) -> Result<()> {
    if stable {
        immutable(path, data, true)
    } else {
        replace(path, data)
    }
}

// Only on a rebuild, clean stale tentative artifacts left by a shorter branch
// or interrupted writer. A new generation never depends on unreferenced files.
fn clean_rebuilt(rows: &Path, openings: &Path, tip: u64, state: &Replay) -> Result<()> {
    for item in fs::read_dir(rows)? {
        let path = item?.path();
        if path.extension().and_then(|s| s.to_str()) == Some("json") {
            if let Some(h) = path.file_stem().and_then(|s| s.to_str()).and_then(|s| s.parse::<u64>().ok()) {
                if h > tip {
                    fs::remove_file(path)?;
                }
            }
        }
    }
    for item in fs::read_dir(openings)? {
        let path = item?.path();
        let Some(name) = path.file_name().and_then(|s| s.to_str()) else { continue };
        let Some(stem) = name.strip_suffix(".json") else { continue };
        if stem.trim_start_matches(['h', 'p']).parse::<u64>().is_ok() && !state.pending.contains_key(name) {
            fs::remove_file(path)?;
        }
    }
    Ok(())
}

impl Published {
    fn publish(&mut self, output: &Path, pins: &Pins, state: &mut Replay, snap: &Snapshot) -> Result<()> {
        let record = state.records.last().ok_or("no final checkpoint")?;
        let end = state.copies.len() as u64;
        if self.height > 0
            && !state.records.iter().any(|r| r.height == self.height && r.root == self.root && r.epoch == self.epoch)
        {
            return Err("prior finalized checkpoint absent from replay".into());
        }
        if record.height < self.height || record.epoch < self.epoch {
            return Err("finalized prefix regressed".into());
        }
        let publication = self.publication.checked_add(1).ok_or("publication overflow")?;
        let branch = self.branch.checked_add(u64::from(snap.changed)).ok_or("branch overflow")?;
        // Only a finalized fix can release the next roster. Keep every prior list.
        let rosters = state.export.roster_bytes(record.height)?;
        let mut log = Vec::new();
        for r in &state.records {
            serde_json::to_writer(&mut log, &r.row)?;
            log.push(b'\n');
        }
        let manifest = if pins.mode == Mode::Stable {
            json!({"genesis":hex(&pins.genesis),"network":hex(&pins.network),"daysSha256":hex(&pins.days),
                "height":record.height,"slot":record.slot,"head":hex(&record.root),"finalizedHeight":record.height,
                "finalizedSlot":record.slot,"finalizedEpoch":record.epoch,"finalizedRoot":hex(&record.root),
                "seenAtHeight":record.row["seenAtHeight"],"seenAtSlot":record.row["seenAtSlot"],
                "recordSha256":record.row["recordSha256"],"observedRecords":state.records.len(),
                "historySha256":hex(&snap.stable),"recordsSha256":hex(&digest(&log))})
        } else {
            json!({"schema":SCHEMA,"name":pins.name,"slotMs":pins.slot_ms,
            "publication":publication,"branch":branch,"network":hex(&pins.network),"genesis":hex(&pins.genesis),
            "daysSha256":hex(&pins.days),"releaseSha256":hex(&pins.release),"profileSha256":hex(&pins.profile),
            "rostersSha256":hex(&digest(&rosters)),"recordsSha256":hex(&digest(&log)),
            "historySha256":hex(&snap.selected),"finalizedHistorySha256":hex(&snap.stable),
            "height":end,"slot":state.last_slot,"head":hex(&state.tip),
                "finalizedEpoch":record.epoch,"finalizedHeight":record.height,"finalizedSlot":record.slot,
                "finalizedRoot":hex(&record.root),"recordSha256":hex(&digest(&record.data)),
                "seenAtHeight":record.row["seenAtHeight"],"seenAtSlot":record.row["seenAtSlot"],
                "observedRecords":state.records.len(),"tentativeFromHeight":record.height+1,
                "tentativeThroughHeight":end
            })
        };
        let manifest = serde_json::to_vec_pretty(&manifest)?;
        let rows = pins.mode.rows(output);
        let openings = output.join("openings");
        let marker = output.join("publishing");
        let rebuilt = state.published_records == 0;
        let start = Instant::now();
        // Readers require this marker absent both before and after reading, and
        // the identical tip manifest after preparing a witness. An interrupted
        // publication leaves the marker in place until a complete replay.
        replace(&marker, &publication.to_be_bytes())?;
        let tentative = output.join("tentative");
        if rebuilt && pins.mode == Mode::Compact {
            clean_rebuilt(&rows, &openings, end, state)?;
        }
        for (h, data) in &state.export.rows {
            let name = format!("{h}.json");
            match pins.mode {
                Mode::Stable if *h > record.height => replace(&tentative.join(name), data)?,
                Mode::Stable => immutable(&rows.join(name), data, *h <= self.height)?,
                Mode::Compact => write_row(&rows.join(name), data, *h <= self.height)?,
            }
        }
        if pins.mode == Mode::Stable {
            let t = json!({"afterHeight":record.height,"height":end,"head":hex(&state.tip),"slot":state.last_slot});
            replace(&tentative.join("tip.json"), &serde_json::to_vec(&t)?)?;
        }
        for (name, (h, data)) in &state.pending {
            write_row(&openings.join(name), data, *h <= self.height)?;
        }
        for r in state.records.iter().skip(state.published_records) {
            immutable(&rows.join("records").join(format!("{}.bin", r.epoch)), &r.data, r.epoch <= self.epoch)?;
        }
        if rebuilt || state.records.len() != state.published_records {
            replace(&rows.join("rosters.json"), &rosters)?;
            replace(&rows.join("records.jsonl"), &log)?;
            replace(&rows.join("record.bin"), &record.data)?;
        }
        replace(&output.join(pins.mode.manifest()), &manifest)?;
        fs::remove_file(&marker)?;
        let guard_ms = start.elapsed().as_millis();
        state.pending.clear();
        // The stable layout promotes rows only once their checkpoint is realized.
        state.export.rows.retain(|(h, _)| pins.mode == Mode::Stable && *h > record.height);
        state.published_records = state.records.len();
        *self = Self {
            height: record.height,
            root: record.root,
            epoch: record.epoch,
            checksum: snap.stable,
            selected: end,
            selected_checksum: snap.selected,
            publication,
            branch,
        };
        print!("publication={publication} branch={branch} guardMs={guard_ms} ");
        Ok(())
    }
}

fn main() -> Result<()> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let (slot_ms, args) = clock_args(&args)?;
    let [flag, mode, args @ ..] = args else { return Err("choose --mode stable or --mode compact".into()) };
    if flag != Path::new("--mode") {
        return Err("explicit output mode required".into());
    }
    let mode = match mode.to_str() {
        Some("stable") => Mode::Stable,
        Some("compact") => Mode::Compact,
        _ => return Err("unsupported output mode".into()),
    };
    let (input, pin, output, once) = match args {
        [i, p, o] => (i, p, o, false),
        [i, p, o, m] if m == Path::new("--once") => (i, p, o, true),
        _ => {
            return Err(
                "usage: native_stream [--slot-ms MS] --mode stable|compact INPUT LIVE.json OUTPUT [--once]".into()
            )
        }
    };
    let pin: Value = serde_json::from_slice(&fs::read(pin)?)?;
    if !pin["tdhFromSlot"].is_null() && pin["tdhFromSlot"] != 0 {
        return Err("the observer validates all TDH days".into());
    }
    let g = profile_genesis(input, &pin, slot_ms)?;
    let profile = serde_json::to_vec_pretty(&release_profile(&g, &pin)?)?;
    let day_digest = hash(&pin, "daysSha256")?;
    let (days, _) = load_days(input, &pin)?;
    let pins = Pins {
        mode,
        name: pin["name"].as_str().ok_or("missing name")?.to_string(),
        network: *g.network_id(),
        genesis: g.anchor.root,
        release: hash(&pin, "releaseSha256")?,
        profile: digest(&profile),
        days: day_digest,
        slot_ms,
    };
    let input = fs::canonicalize(input)?;
    let candidate = if output.try_exists()? {
        fs::canonicalize(output)?
    } else {
        let parent = output.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or(Path::new("."));
        fs::canonicalize(parent)?.join(output.file_name().ok_or("output needs a directory name")?)
    };
    if candidate.starts_with(&input) || input.starts_with(&candidate) {
        return Err("use a disjoint output directory".into());
    }
    fs::create_dir_all(&candidate)?;
    let output = fs::canonicalize(&candidate)?;
    if candidate != output {
        return Err("redirected output directory".into());
    }
    let guard = fs::File::options().write(true).create(true).truncate(false).open(output.join("writer.lock"))?;
    guard.try_lock().map_err(|e| format!("output busy: {e}"))?;
    let mut old = claim(&output, &pins)?;
    let rows = mode.rows(&output);
    let subdir = if mode == Mode::Stable { "tentative" } else { "openings" };
    for path in [&rows, &rows.join("records"), &output.join(subdir)] {
        fs::create_dir_all(path)?;
        if fs::canonicalize(path)? != *path {
            return Err("redirected output directory".into());
        }
    }
    let mut state = Replay::new(&g, &days)?;
    immutable(&rows.join("profile.json"), &profile, old.height > 0)?;
    immutable(&rows.join("anchor.json"), &serde_json::to_vec(&state.export.anchor)?, old.height > 0)?;
    let tipfile = input.join("tip.json");
    let mut previous = None;
    eprintln!("ready, name={}, slotMs={}, prior finalized height={}", pins.name, slot_ms, old.height);
    loop {
        if !once && output.join("STOP").try_exists()? {
            return Ok(());
        }
        let started = Instant::now();
        let raw = load(&tipfile)?;
        if raw.is_none() || raw == previous {
            if once {
                return Err("tip unavailable".into());
            }
            thread::sleep(Duration::from_millis(40));
            continue;
        }
        let tip: Value = serde_json::from_slice(raw.as_ref().unwrap())?;
        let snapshot = Snapshot::read(&input, &tip, &old, &state);
        if load(&tipfile)? != raw {
            if once {
                return Err("tip changed during read".into());
            }
            continue;
        }
        let mut snapshot = snapshot?;
        if snapshot.reset {
            eprintln!("tentative branch changed, rebuilding");
            state = Replay::new(&g, &days)?;
        }
        let start = state.copies.len();
        for bytes in snapshot.blocks.drain(..).skip(start) {
            state.push(&g, bytes, mode)?;
        }
        state.check(&tip)?;
        if load(&tipfile)? != raw {
            if once {
                return Err("tip changed during replay".into());
            }
            continue;
        }
        old.publish(&output, &pins, &mut state, &snapshot)?;
        println!(
            "height={} stable={} epoch={} elapsedMs={}",
            old.selected,
            old.height,
            old.epoch,
            started.elapsed().as_millis()
        );
        if once {
            return Ok(());
        }
        previous = raw;
    }
}

#[cfg(all(test, windows))]
mod publication_tests {
    use super::{rename_with_retry, replace};
    use std::{env, fs, io::Error, os::windows::fs::OpenOptionsExt};

    #[test]
    fn retry_budget_and_error_propagation() {
        let mut codes = [5, 32, 33, 5, 32, 33, 5, 32].into_iter();
        let mut waits = Vec::new();
        let result = rename_with_retry(
            || Err(Error::from_raw_os_error(codes.next().unwrap())),
            |delay| waits.push(delay.as_millis()),
        );
        assert_eq!(result.unwrap_err().raw_os_error(), Some(32));
        assert_eq!(waits, [5, 10, 20, 40, 80, 160, 320]);
        let missing = rename_with_retry(|| Err(Error::from_raw_os_error(2)), |_| panic!("unexpected retry"));
        assert_eq!(missing.unwrap_err().raw_os_error(), Some(2));
        rename_with_retry(|| Ok(()), |_| panic!("unexpected retry")).unwrap();
    }

    #[test]
    fn reader_releases_destination_during_backoff() {
        let dir = env::temp_dir().join(format!("stream-rename-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let dest = dir.join("stable.json");
        let tmp = dest.with_extension("partial");
        fs::write(&dest, b"old").unwrap();
        fs::write(&tmp, b"new").unwrap();
        let mut reader = Some(fs::File::options().read(true).share_mode(1).open(&dest).unwrap());
        rename_with_retry(
            || fs::rename(&tmp, &dest),
            |_| {
                assert_eq!(fs::read(&dest).unwrap(), b"old");
                assert_eq!(fs::read(&tmp).unwrap(), b"new");
                drop(reader.take());
            },
        )
        .unwrap();
        assert!(reader.is_none());
        assert_eq!(fs::read(&dest).unwrap(), b"new");
        assert!(!tmp.try_exists().unwrap());
        fs::remove_file(dest).unwrap();
        fs::remove_dir(dir).unwrap();
    }

    #[test]
    fn persistent_denial_keeps_both_files() {
        let dir = env::temp_dir().join(format!("stream-denied-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let dest = dir.join("tip.json");
        fs::write(&dest, b"old").unwrap();
        let reader = fs::File::options().read(true).share_mode(1).open(&dest).unwrap();
        let err = replace(&dest, b"new").unwrap_err().downcast::<Error>().unwrap();
        assert!(matches!(err.raw_os_error(), Some(5 | 32 | 33)));
        assert_eq!(fs::read(&dest).unwrap(), b"old");
        assert_eq!(fs::read(dest.with_extension("partial")).unwrap(), b"new");
        drop(reader);
        replace(&dest, b"replayed").unwrap();
        assert_eq!(fs::read(&dest).unwrap(), b"replayed");
        fs::remove_file(dest).unwrap();
        fs::remove_dir(dir).unwrap();
    }
}
