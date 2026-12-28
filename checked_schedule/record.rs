//! Run or replay the six-process recovery trial with the candidate Validator API.
//! This reads local finality. The bytes alone cannot prove it to another node.
use super::*;
use chain_block::finalized::{record, Record};
use chain_state::StateCommitment;
use chain_tx::{block::SignedBlockHeader, hash::unhex};
use std::{env, fs, path::PathBuf};

#[derive(Default)]
struct Checkpoints {
    pending: Option<(SignedBlockHeader, StateCommitment)>,
    exported: Vec<u64>,
}

impl Checkpoints {
    fn applied(&mut self, c: &Chain, row: &Value) -> Option<Record> {
        // The local proposer generated the header and state. Every follower
        // checked both encodings against the signed block and its own execution.
        let slot = c.slot;
        let header = SignedBlockHeader::decode(&unhex(row["header"].as_str().unwrap()).unwrap()).unwrap();
        let state = unhex(row["state"].as_str().unwrap()).unwrap();
        let (words, tail) = state.as_chunks::<32>();
        assert!(tail.is_empty());
        let commitment = StateCommitment::from_words(words.try_into().unwrap()).unwrap();
        assert_eq!(header.block_root(), c.root);
        assert!(record(&c.state, &c.sched, &header, &commitment).is_none(), "unfinalized tip at {slot}");
        if matches!(slot, 436 | 460 | 470) {
            assert!(self.pending.replace((header, commitment)).is_none());
        }
        let (target, fields) = self.pending.as_ref()?;
        let candidate = record(&c.state, &c.sched, target, fields);
        if slot < target.slot + 8 {
            assert!(candidate.is_none(), "premature record at {slot}");
            return None;
        }
        assert_eq!(slot, target.slot + 8);
        let accepted = candidate.unwrap();
        assert_eq!(accepted.root, finality(c).finalized.root);
        assert_eq!(accepted.epoch, target.slot / 2);
        assert_eq!(accepted.time_ms, fields.native_time);
        assert_eq!(&accepted.header, target);
        assert_eq!(&accepted.commitment, fields);
        self.exported.push(target.height);
        self.pending = None;
        Some(accepted)
    }

    fn finish(self) {
        assert!(self.pending.is_none());
        assert_eq!(self.exported, [12, 36, 46]);
    }
}

#[test]
fn validate() {
    let mut checkpoints = Checkpoints::default();
    nodes::validate_with(|dir, index, id, c, row| {
        if let Some(accepted) = checkpoints.applied(c, row) {
            let name = format!("final-{index}-{}.json", accepted.header.height);
            let value = json!({"keyId": hex(id), "record": hex(&accepted.encode())});
            stream::publish(dir, &name, &value);
        }
    });
    checkpoints.finish();
}

#[test]
fn recovery_records() {
    let dir = PathBuf::from(env::var_os("STREAM_DIR").unwrap());
    let output = PathBuf::from(env::var_os("RECORD_DIR").unwrap());
    let keys = PathBuf::from(env::var_os("CHECKED_SIGNER_DIR").unwrap());
    let (mut c, signers, _) = start(&keys, schedule(24 * DAY_MS, 30 * DAY_MS));
    for slot in [2, 3, 4, 30, 54, 78, 120] {
        step(&mut c, &signers, slot, |_, _, _, _| {});
    }
    drop(signers);
    assert_eq!(hex(&c.root), "0xd7f2939e04a075e051c17910282477b6536308677ba09c825c9a48bd4388dd6d");

    let mut checkpoints = Checkpoints::default();
    for slot in 432..=478 {
        let row: Value = serde_json::from_slice(&fs::read(dir.join(format!("{slot}.json"))).unwrap()).unwrap();
        observer::check_block(&mut c, slot, &row);
        if let Some(accepted) = checkpoints.applied(&c, &row) {
            fs::write(output.join(format!("{}.bin", accepted.header.height)), accepted.encode()).unwrap();
        }
    }
    checkpoints.finish();
    assert_eq!(hex(&c.root), "0x5fad4abc4ae7c17d57a66b323c7a8bca0a38d5f4f7369b6eca289a175bdda1bc");
}
