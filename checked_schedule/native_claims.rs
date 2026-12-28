//! Export ordered state proofs from the last finalized state of a checked
//! branch. The selected tip can be later than the record it finalizes.
//! These proofs open that record. They are not evidence of consensus.

mod native_history;
use chain_node::store::Store;
use chain_tx::hash::{hex, unhex};
use native_history::Result;
use serde_json::{json, Value};
use std::{collections::BTreeSet, env, fs, path::PathBuf, time::Instant};

fn keys(pin: &Value) -> Result<Vec<Vec<u8>>> {
    let rows = pin["stateKeys"].as_array().ok_or("expected stateKeys")?;
    if !(1..=64).contains(&rows.len()) {
        return Err("expected one to 64 state keys for offline export".into());
    }
    let mut unique = BTreeSet::new();
    let mut ordered = Vec::new();
    for item in rows {
        let name = item.as_str().ok_or("expected a state key")?;
        let key = unhex(name).ok_or("invalid state key")?;
        if !(2..=128).contains(&key.len()) || name != hex(&key) || !unique.insert(key.clone()) {
            return Err("expected distinct canonical state keys of 2 to 128 bytes".into());
        }
        ordered.push(key);
    }
    Ok(ordered)
}

fn main() -> Result<()> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let [input, pin, output] = args.as_slice() else {
        return Err("usage: native_claims INPUT PIN.json NEW_OUTPUT_DIRECTORY".into());
    };
    let pin: Value = serde_json::from_slice(&fs::read(pin)?)?;
    let requested = keys(&pin)?;
    let target = pin["height"].as_u64().ok_or("expected a head height")?;
    let g = native_history::read_genesis(input, &pin)?;
    let mut bundle = None;
    let mut timing = Vec::new();
    native_history::replay_with(&g, input, &pin, output, |driver, _, block| {
        if block.header.height != target {
            return Ok(());
        }
        let engine = driver.chain();
        let record = engine
            .finalized_record()
            .map_err(|e| format!("final record failed: {e:?}"))?
            .ok_or("no finalized record at the selected head")?;
        let state = engine.store().finalized_state();
        let mut proofs = Vec::new();
        for key in &requested {
            let started = Instant::now();
            let proof = record
                .state_proof(state, key)
                .ok_or("cannot prove state key")?;
            let bytes = proof.encode();
            let opened = started.elapsed().as_nanos();
            let verifying = Instant::now();
            let member = record
                .membership(key, &bytes)
                .ok_or("native state proof did not verify")?;
            let verified = verifying.elapsed().as_nanos();
            if member != proof.proof.value.is_some() {
                return Err("inconsistent state membership".into());
            }
            timing.push(json!({
                "key":hex(key), "bytes":bytes.len(), "member":member,
                "generateVerifyEncodeNs":opened, "decodeVerifyNs":verified
            }));
            proofs.push(json!({"key":hex(key),"member":member,"stateProof":hex(&bytes)}));
        }
        bundle = Some(json!({"record":hex(&record.encode()),"proofs":proofs}));
        Ok(())
    })?;
    let answer = bundle.ok_or("missing state proof bundle")?;
    if answer["record"] != hex(&fs::read(output.join("record.bin"))?) {
        return Err("state proofs differ from the reopened checkpoint".into());
    }
    fs::write(output.join("claims.json"), serde_json::to_vec(&answer)?)?;
    fs::write(
        output.join("opening-cost.json"),
        serde_json::to_vec(&timing)?,
    )?;
    Ok(())
}
