//! Follow a single synthetic branch in another process using the same validator
//! implementation. No producer state, rating requests or remote clock are inputs.
use super::*;
use chain_tx::hash::unhex;
use std::{
    env, fs,
    io::ErrorKind,
    path::PathBuf,
    thread,
    time::{Duration, Instant},
};

fn wait_for_frame(dir: &Path, slot: u64, previous: u64, timeout: Duration) -> Option<Value> {
    let start = Instant::now();
    let path = dir.join(format!("{slot}.json"));
    let stopped = dir.join("stopped.json");
    loop {
        match fs::read(&path) {
            Ok(bytes) => return Some(serde_json::from_slice(&bytes).unwrap()),
            Err(e) if e.kind() == ErrorKind::NotFound => {
                // STOP is a request. The producer can still be sealing a block.
                // Only its final marker, published after the last frame, ends the stream.
                if stopped.try_exists().unwrap() {
                    let end: Value = serde_json::from_slice(&fs::read(&stopped).unwrap()).unwrap();
                    let last = end["lastSlot"].as_u64().unwrap();
                    if last < slot {
                        assert_eq!(last, previous, "producer and observer disagree on the final slot");
                        assert!(dir.join("STOP").try_exists().unwrap(), "stream ended early");
                        return None;
                    }
                    // The frame and end marker may both have appeared since our first read.
                    let bytes = fs::read(&path).unwrap_or_else(|e| panic!("missing slot {slot}: {e}"));
                    return Some(serde_json::from_slice(&bytes).unwrap());
                }
                assert!(start.elapsed() < timeout, "timed out waiting for slot {slot}");
                thread::sleep(Duration::from_millis(50));
            }
            Err(e) => panic!("cannot read {}: {e}", path.display()),
        }
    }
}

pub(super) fn check_block(c: &mut Chain, slot: u64, row: &Value) -> Value {
    let raw = unhex(row["raw"].as_str().unwrap()).unwrap();
    let matched = copy::match_bytes(&raw, &NID, &c.sched, &common::KeysBls).unwrap();
    let header = &matched.block().header;
    assert_eq!(header.slot, slot);
    assert_eq!(header.height, c.height + 1);
    assert_eq!(header.parent_root, c.root);
    let inputs = frame::Inputs { bls: &common::KeysBls, ..c.inputs() };
    let applied = *verdict(frame::apply_block(&c.parent(), &matched, slot, &inputs).unwrap());
    assert!(applied.results.iter().all(|r| r.code == 0));
    assert_eq!(row["header"], hex(&header.encode()));
    assert_eq!(row["state"], hex(&applied.commitment.words().concat()));

    c.state.commit(applied.prepared).unwrap();
    c.lists.keep(&applied.fixes);
    c.beside = applied.beside;
    c.root = matched.root();
    c.height = header.height;
    c.slot = slot;
    if slot >= 435 {
        let key = state_keys::rating_total(1, &principal(c, 0), NIC, &ZERO32);
        let rating = typed::get::<typed::RatingTotal, _>(&c.state, &key).unwrap();
        assert_eq!(row["nic"], json!(rating.sum));
    }
    let checked = json!({
        "slot": c.slot,
        "height": c.height,
        "root": hex(&c.root),
        "finalizedRoot": hex(&finality(c).finalized.root),
    });
    for (key, value) in checked.as_object().unwrap() {
        assert_eq!(&row[key], value, "producer disagrees at slot {slot} on {key}");
    }
    checked
}

#[test]
fn observe() {
    let dir = PathBuf::from(env::var_os("STREAM_DIR").unwrap());
    let last = env::var("STREAM_LAST_SLOT").map_or(u64::MAX, |s| s.parse().unwrap());
    let interval = Duration::from_millis(env::var("STREAM_INTERVAL_MS").unwrap().parse().unwrap());
    let timeout = Duration::from_secs(180).max(interval.saturating_mul(3));
    assert!(last >= 436);
    let keys = PathBuf::from(env::var_os("CHECKED_SIGNER_DIR").unwrap()).join("observer");
    fs::create_dir(&keys).unwrap();
    let (mut c, signers, _) = start(&keys, schedule(24 * DAY_MS, 30 * DAY_MS));
    for slot in [2, 3, 4, 30, 54, 78, 120] {
        step(&mut c, &signers, slot, |_, _, _, _| {});
    }
    drop(signers);
    assert_eq!(hex(&c.root), "0xd7f2939e04a075e051c17910282477b6536308677ba09c825c9a48bd4388dd6d");
    for slot in 432..=last {
        let Some(row) = wait_for_frame(&dir, slot, c.slot, timeout) else { break };
        let checked = check_block(&mut c, slot, &row);
        let output = dir.join(format!("checked-{slot}.json"));
        if output.try_exists().unwrap() {
            // A restarted observer must reconstruct the same history.
            assert_eq!(serde_json::from_slice::<Value>(&fs::read(output).unwrap()).unwrap(), checked);
        } else {
            let tmp = output.with_extension("tmp");
            fs::write(&tmp, serde_json::to_vec(&checked).unwrap()).unwrap();
            fs::rename(tmp, output).unwrap();
        }
    }
}
