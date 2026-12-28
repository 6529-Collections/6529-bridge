//! One process drives six synthetic validators on the checked test schedule.
//! The wall clock paces delivery. Native time still advances one hour per slot.
use super::*;
use std::{
    env, fs,
    io::ErrorKind,
    path::PathBuf,
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

fn millis(at: SystemTime) -> u64 {
    at.duration_since(UNIX_EPOCH).unwrap().as_millis().try_into().unwrap()
}

pub(super) fn publish(dir: &Path, name: &str, value: &Value) {
    let path = dir.join(name);
    assert!(!path.try_exists().unwrap(), "use a fresh stream directory");
    let pending = path.with_extension("partial");
    fs::write(&pending, serde_json::to_vec(value).unwrap()).unwrap();
    fs::rename(pending, path).unwrap();
}

// The runner publishes each command by atomic rename before its chosen slot.
fn request(dir: &Path, slot: u64) -> Option<(i64, u64)> {
    let path = dir.join(format!("nic-{slot}.txt"));
    let input = match fs::read_to_string(&path) {
        Ok(input) => input,
        Err(e) if e.kind() == ErrorKind::NotFound => return None,
        Err(e) => panic!("reading NIC input for slot {slot}: {e}"),
    };
    let value = input.trim().parse().unwrap();
    assert!(slot >= 437 && (1..=40).contains(&value));
    Some((value, millis(fs::metadata(path).unwrap().modified().unwrap())))
}

#[test]
fn produce() {
    let dir = PathBuf::from(env::var_os("STREAM_DIR").unwrap());
    let signer_dir = PathBuf::from(env::var_os("CHECKED_SIGNER_DIR").unwrap()).join("stream");
    fs::create_dir(&signer_dir).unwrap();
    let interval = Duration::from_millis(env::var("STREAM_INTERVAL_MS").unwrap().parse().unwrap());
    let last: u64 = env::var("STREAM_LAST_SLOT").ok().map(|s| s.parse().unwrap()).unwrap_or(u64::MAX);
    assert!(last >= 436);
    let (mut c, signers, files) = start(&signer_dir, schedule(24 * DAY_MS, 30 * DAY_MS));
    let genesis = c.root;
    let prelude: Vec<_> = [2, 3, 4, 30, 54, 78, 120]
        .into_iter()
        .map(|s| step(&mut c, &signers, s, |_, _, _, _| {}))
        .collect();
    let anchor = c.root;
    let mix = chain_state::randao::state(&c.state).unwrap().mix;
    let mut ratings = Ratings::initial();
    let mut next = Instant::now();
    for slot in 432..=last {
        thread::sleep(next.saturating_duration_since(Instant::now()));
        if dir.join("STOP").try_exists().unwrap() {
            break;
        }
        next = Instant::now() + interval;
        let row = ratings.propose(&dir, &mut c, &signers, slot, None);
        if slot == 433 {
            let header = history_header(&c, files, genesis, &prelude, anchor, mix);
            publish(&dir, "header.json", &header);
        }
        ratings.advance(&row);
        publish(&dir, &format!("{slot}.json"), &row);
    }
    publish(&dir, "stopped.json", &json!({"lastSlot":c.slot}));
}

pub(super) struct Ratings {
    nic: i64,
    prior_version: u64,
    nonce: u64,
}

impl Ratings {
    pub(super) fn initial() -> Self {
        // The second identity rates the first at height 10, then sets REP.
        Self { nic: 31, prior_version: 10, nonce: 2 }
    }

    pub(super) fn advance(&mut self, row: &Value) {
        if let Some(value) = row.get("requestedNic") {
            let next = value.as_i64().unwrap();
            assert!((1..=40).contains(&next));
            assert_ne!(next, self.nic);
            self.nic = next;
            self.prior_version = row["height"].as_u64().unwrap();
            self.nonce += 1;
        }
        if row["slot"].as_u64().unwrap() >= 435 {
            assert_eq!(row["nic"], self.nic);
        }
    }

    pub(super) fn propose(
        &self,
        dir: &Path,
        c: &mut Chain,
        signers: &Signers,
        slot: u64,
        votes: Option<VoteItem>,
    ) -> Value {
        let update = request(dir, slot);
        let nic = update.map_or(self.nic, |(value, _)| value);
        let mut row = produce_step(c, signers, slot, Some(nic), votes, |chain, _, slot, body| {
            if update.is_some() {
                let op = Op::RatingSet(RatingSet {
                    matter: NIC,
                    target_kind: 1,
                    target: principal(chain, 0),
                    category: ZERO32,
                    category_name: String::new(),
                    value: nic,
                    prior_version: self.prior_version,
                });
                body.txs.push(tx(1, principal(chain, 1), op, slot, self.nonce));
            }
        });
        assert_eq!(chain_tx::outbox::root_of(&c.beside.outbox), ZERO32);
        if slot % 24 == 0 {
            row["roster"] = roster_json(c, c.sched.cycle_day(slot).unwrap() as u32);
        }
        if slot >= 435 {
            let id = principal(c, 0);
            for (name, matter, category, expected) in [("nic", NIC, ZERO32, nic), ("rep", REP, ALL, 17)] {
                let key = state_keys::rating_total(1, &id, matter, &category);
                let total = typed::get::<typed::RatingTotal, _>(&c.state, &key).unwrap();
                assert_eq!((total.sum, total.raters), (i128::from(expected), 1));
                row[name] = json!(total.sum);
            }
        }
        if let Some((value, requested)) = update {
            row["requestedNic"] = json!(value);
            row["requestedMs"] = json!(requested);
        }
        row["producedMs"] = json!(millis(SystemTime::now()));
        row
    }
}
