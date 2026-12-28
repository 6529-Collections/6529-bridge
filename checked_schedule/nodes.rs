//! Six validator processes on a single synthetic branch. The local file
//! exchange is synchronous and stops if any process stops participating.
use super::*;
use chain_tx::hash::unhex;
use std::{
    env, fs,
    io::ErrorKind,
    path::PathBuf,
    thread,
    time::{Duration, Instant},
};
use stream::{publish, Ratings};

struct Peer {
    dir: PathBuf,
    index: u8,
    id: B32,
    timeout: Duration,
}

impl Peer {
    fn receive(&self, name: &str) -> Value {
        let path = self.dir.join(name);
        let start = Instant::now();
        loop {
            match fs::read(&path) {
                Ok(bytes) => return serde_json::from_slice(&bytes).unwrap(),
                Err(e) if e.kind() == ErrorKind::NotFound => {
                    assert!(start.elapsed() < self.timeout, "waiting for {name}");
                    thread::sleep(Duration::from_millis(10));
                }
                Err(e) => panic!("reading {name}: {e}"),
            }
        }
    }

    // Each committee member signs its own state at the previous slot.
    // Only the proposer collects those shares for the next block.
    fn votes(&self, c: &Chain, signer: &ChainSigner, proposer: bool) -> (bool, Option<VoteItem>) {
        if c.slot < 432 {
            return (false, None);
        }
        let (vote, req, mask, ids) = vote_duties(c);
        let name = |id: &B32| format!("vote-{}-{}.json", c.slot, hex(id));
        let member = ids.contains(&self.id);
        if member {
            let sig = signer.sign_vote(&req).unwrap();
            publish(&self.dir, &name(&self.id), &json!(hex(sig.as_bytes())));
        }
        if !proposer {
            return (member, None);
        }
        let sigs: Vec<_> = ids
            .iter()
            .map(|id| {
                let share = self.receive(&name(id));
                keys::bls::Signature::from_bytes(&unhex(share.as_str().unwrap()).unwrap()).unwrap()
            })
            .collect();
        (member, Some(vote_item(vote, mask, &sigs)))
    }

    fn confirm(&self, c: &Chain, proposal: bool, vote: bool) {
        let slot = c.slot;
        let name = |i| format!("node-{i}-{slot}.json");
        let checked = json!({
            "slot":slot, "height":c.height, "root":hex(&c.root), "finalizedRoot":hex(&finality(c).finalized.root),
            "node":self.index, "keyId":hex(&self.id), "pid":std::process::id(), "proposal":proposal, "vote":vote,
            "voteSlot":vote.then_some(slot - 1)
        });
        publish(&self.dir, &name(self.index), &checked);
        let mut proposals = 0;
        let mut votes = 0;
        for i in 0..6 {
            let peer = self.receive(&name(i));
            assert_eq!(peer["node"], i);
            for field in ["slot", "height", "root", "finalizedRoot"] {
                assert_eq!(peer[field], checked[field], "node {i}, slot {slot}, field {field}");
            }
            proposals += u32::from(peer["proposal"].as_bool().unwrap());
            votes += u32::from(peer["vote"].as_bool().unwrap());
        }
        assert_eq!(proposals, 1);
        assert_eq!(votes, if slot == 432 { 0 } else { 3 });
    }
}

#[test]
fn validate() {
    validate_with(|_, _, _, _, _| {});
}

// The pinned stream has no checkpoint export API. A candidate test can
// supply a callback after each process has independently applied the block.
pub(super) fn validate_with(mut on_block: impl FnMut(&Path, u8, &B32, &Chain, &Value)) {
    let index: u8 = env::var("NODE_INDEX").unwrap().parse().unwrap();
    assert!(index < 6);
    let interval = Duration::from_millis(env::var("STREAM_INTERVAL_MS").unwrap().parse().unwrap());
    let last = env::var("STREAM_LAST_SLOT").map_or(u64::MAX, |s| s.parse().unwrap());
    assert!(last >= 436);
    let peer = Peer {
        dir: PathBuf::from(env::var_os("STREAM_DIR").unwrap()),
        index,
        id: SecretKey::from_ikm(&[index + 1; 32]).unwrap().public_key().key_id(),
        timeout: Duration::from_secs(180).max(interval.saturating_mul(3)),
    };
    // Reproduce the shared fixture parent locally, then drop every other signer.
    let keys = PathBuf::from(env::var_os("CHECKED_SIGNER_DIR").unwrap()).join(format!("node-{index}"));
    fs::create_dir(&keys).unwrap();
    let (mut c, mut signers, files) = start(&keys, schedule(24 * DAY_MS, 30 * DAY_MS));
    let genesis = c.root;
    let prelude: Vec<_> =
        [2, 3, 4, 30, 54, 78, 120].into_iter().map(|s| step(&mut c, &signers, s, |_, _, _, _| {})).collect();
    let anchor = c.root;
    let mix = chain_state::randao::state(&c.state).unwrap().mix;
    assert_eq!(hex(&anchor), "0xd7f2939e04a075e051c17910282477b6536308677ba09c825c9a48bd4388dd6d");
    signers.retain(|id, _| *id == peer.id);
    assert_eq!(signers.len(), 1);
    let mut ratings = Ratings::initial();
    let mut next = Instant::now();
    for slot in 432..=last {
        // Node zero paces the test clock. Proposer selection stays with the validator.
        let tick = format!("tick-{slot}.json");
        if index == 0 {
            thread::sleep(next.saturating_duration_since(Instant::now()));
            next = Instant::now() + interval;
            publish(&peer.dir, &tick, &json!(!peer.dir.join("STOP").try_exists().unwrap()));
        }
        if !peer.receive(&tick).as_bool().unwrap() {
            break;
        }
        let proposer = {
            let inputs = frame::Inputs { bls: &common::KeysBls, ..c.inputs() };
            frame::slot_step(&c.parent(), slot, &inputs).unwrap().proposer().key_id == peer.id
        };
        let (voted, votes) = peer.votes(&c, &signers[&peer.id], proposer);
        let name = format!("{slot}.json");
        let row = if proposer {
            let row = ratings.propose(&peer.dir, &mut c, &signers, slot, votes);
            if slot == 433 {
                let header = history_header(&c, files, genesis, &prelude, anchor, mix);
                publish(&peer.dir, "header.json", &header);
            }
            publish(&peer.dir, &name, &row);
            row
        } else {
            let row = peer.receive(&name);
            observer::check_block(&mut c, slot, &row);
            row
        };
        ratings.advance(&row);
        peer.confirm(&c, proposer, voted);
        on_block(&peer.dir, index, &peer.id, &c, &row);
    }
    if index == 0 {
        publish(&peer.dir, "stopped.json", &json!({"lastSlot":c.slot}));
    }
}
