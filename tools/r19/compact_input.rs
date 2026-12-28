//! Open the finality inputs of the native compact-link experiment on a
//! pinned, offline branch. Only the normal Validator libraries execute it.
//! The post-state of an unfinalized block is a witness, never an anchor.

mod native_history;

use chain_node::{engine::tree::Held, genesis::Genesis};
use chain_state::{keys, StateProof};
use chain_tx::hash::hex;
use native_history::{Driver, Result};
use serde_json::{json, Value};
use std::{collections::BTreeMap, env, fs, path::PathBuf};

fn openings(held: &Held, wanted: Vec<Vec<u8>>) -> Result<Vec<u8>> {
    let h = &held.header;
    let root = h.block_root();
    let mut proofs = BTreeMap::new();
    for key in wanted {
        let proof = StateProof {
            header_version: chain_tx::block::HEADER_VERSION,
            header_fields_hash: h.fields_hash(),
            fields: held.applied.commitment.clone(),
            proof: held.applied.prepared.prove(&key)?,
        };
        proof.verify(&root)?;
        proofs.insert(hex(&key), hex(&proof.encode()));
    }
    Ok(serde_json::to_vec(&json!({
        "epoch":h.slot/8, "slot":h.slot, "height":h.height,
        "root":hex(&root), "proofs":proofs,
    }))?)
}

fn parent_inputs(t: u64, proposer_window: u16) -> Vec<Vec<u8>> {
    let mut wanted = vec![
        keys::finality(),
        keys::checkpoint(t - 2),
        keys::checkpoint(t - 1),
        keys::participation(t - 1),
    ];
    wanted.extend((t - 3..t).map(keys::randao_mix));
    // Rule 3 turns on the four-epoch proposer window. The union of
    // windows for epochs t and t+1 covers five participation records.
    if proposer_window == 4 {
        wanted.extend((t - 7..t - 2).map(keys::participation));
    }
    wanted
}

/// Capture only locally verified witnesses. Both exporters call this after
/// the native driver accepts the block as the selected head.
pub(crate) fn capture(
    g: &Genesis,
    driver: &Driver,
    held: &Held,
    last: u64,
    rows: &mut BTreeMap<String, Vec<u8>>,
) -> Result<()> {
    let h = &held.header;
    let epoch = h.slot / 8;
    let first = epoch > last;
    if !first || epoch < 4 {
        return Ok(());
    }
    // Keep the first actual block after the boundary for diagnostics.
    // Only a produced epoch start can be the endorsed target.
    let finality = openings(held, vec![keys::finality()])?;
    if h.slot % 8 != 0 {
        rows.insert(format!("h{epoch}.json"), finality);
        return Ok(());
    }
    rows.insert(format!("{epoch}.json"), finality);
    // An absent or older parent cannot supply this link. In particular
    // a missing epoch is not evidence that its participation was zero.
    if let Some(parent) = driver.chain().tree().get(&h.parent_root) {
        if parent.header.slot / 8 + 1 == epoch {
            // Rule 3 activates on day 2 of the selected schedule. Use
            // the rule at the epoch start, including a missed parent slot.
            let window = g
                .schedule
                .rules_at(h.slot)
                .ok_or("missing epoch rule")?
                .proposer_window();
            rows.insert(
                format!("p{epoch}.json"),
                openings(parent, parent_inputs(epoch, window))?,
            );
        }
    }
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let (slot_ms, args) = native_history::clock_args(&args)?;
    let [input, pin, output] = args else {
        return Err(
            "usage: compact_input [--slot-ms MS] INPUT PIN.json NEW_OUTPUT_DIRECTORY".into(),
        );
    };
    let pin: Value = serde_json::from_slice(&fs::read(pin)?)?;
    let g = native_history::profile_genesis(input, &pin, slot_ms)?;
    let mut rows = BTreeMap::new();
    let mut last = 0;
    native_history::replay_with(&g, input, &pin, output, |driver, held, block| {
        capture(&g, driver, held, last, &mut rows)?;
        last = block.header.slot / 8;
        Ok(())
    })?;
    // Publish openings together only after the pin, history, engine,
    // finalized record, read port and restart checks have passed.
    for (name, bytes) in rows {
        fs::write(output.join(name), bytes)?;
    }
    Ok(())
}
