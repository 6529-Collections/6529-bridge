//! Reproduce public v1 openings with the native proof builder and signed
//! transaction verifier. The endpoint is the replay's last finalized record.
mod native_history;
use chain_block::{
    codec::SEC_TXS,
    copy::match_bytes,
    finalized::Record,
    history_proof::{Ancestry, AncestryBuilder, Inclusion, TransactionProof},
};
use chain_node::bls::KeysBls;
use chain_tx::hash::hex;
use native_history::Result;
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, BTreeSet},
    env, fs,
    path::PathBuf,
};

fn main() -> Result<()> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let (slot_ms, args) = native_history::clock_args(&args)?;
    let [input, pin, output] = args else {
        return Err(
            "usage: native_opening [--slot-ms MS] INPUT PIN.json NEW_OUTPUT_DIRECTORY".into(),
        );
    };
    let pin: Value = serde_json::from_slice(&fs::read(pin)?)?;
    let mut heights: BTreeSet<u64> = serde_json::from_value(pin["ancestorHeights"].clone())?;
    let txs: BTreeSet<(u64, u32)> = serde_json::from_value(pin["transactionPositions"].clone())?;
    heights.extend(txs.iter().map(|(h, _)| *h));
    let genesis = native_history::profile_genesis(input, &pin, slot_ms)?;
    let mut roots = BTreeMap::new();
    roots.insert(0, genesis.anchor.root);
    let mut results = BTreeMap::new();
    native_history::replay_with(&genesis, input, &pin, output, |_, held, block| {
        let height = block.header.height;
        if heights.contains(&height) {
            roots.insert(height, block.header.block_root());
        }
        if txs.range((height, 0)..=(height, u32::MAX)).next().is_some() {
            results.insert(height, held.applied.results.clone());
        }
        Ok(())
    })?;
    let end =
        Record::decode(&fs::read(output.join("record.bin"))?).ok_or("bad finalized record")?;
    let last = end.header.height;
    let mut builders = BTreeMap::new();
    for &height in &heights {
        let root = *roots
            .get(&height)
            .ok_or("requested block absent from history")?;
        let builder =
            AncestryBuilder::new(&end, height, root).ok_or("opening outside finalized prefix")?;
        builders.insert(height, builder);
    }
    let bls = KeysBls::new();
    // Stream the signed prefix. The native builder checks continuity and binds
    // the closing root. The selected transaction blocks also match the replay.
    let mut selected = BTreeMap::new();
    for height in 1..=last {
        let raw = fs::read(input.join("blocks").join(format!("{height}.bin")))?;
        let matched = match_bytes(&raw, &end.header.network_id, &genesis.schedule, &bls)
            .map_err(|e| format!("block copy {height}: {e:?}"))?;
        if matched.block().header.height != height
            || roots
                .get(&height)
                .is_some_and(|root| *root != matched.root())
        {
            return Err("wrong archived block".into());
        }
        for (&ancestor, builder) in &mut builders {
            if ancestor < last {
                builder.push(&matched).ok_or("not a contiguous prefix")?;
            }
        }
        if results.contains_key(&height) {
            selected.insert(height, matched);
        }
    }

    let mut openings = BTreeMap::new();
    for (height, builder) in builders {
        let bytes = builder.finish().ok_or("unverified path")?.encode();
        let proof = Ancestry::decode(&bytes).ok_or("ancestry codec mismatch")?;
        if !proof.verify(&end, height, &roots[&height]) {
            return Err("invalid ancestry".into());
        }
        fs::write(output.join(format!("ancestry-{height}-{last}.bin")), bytes)?;
        openings.insert(height, proof);
    }
    for (height, index) in txs {
        let block = selected.get(&height).ok_or("transaction block absent")?;
        let h = &block.block().header;
        let rules = genesis
            .schedule
            .rules_at(h.slot)
            .ok_or("missing native rules")?;
        let signed = block
            .block()
            .body
            .section(SEC_TXS)
            .and_then(|s| s.items.get(index as usize))
            .ok_or("transaction absent")?;
        let id = block.tx_ids()[index as usize];
        let row = results[&height][index as usize];
        let ancestry = &openings[&height];
        let mut answer = json!({
            "target_height":last, "target_root":hex(&end.root), "tx_block_height":height,
            "tx_block_root":hex(&block.root()), "tx_ancestry":hex(&ancestry.encode()),
            "tx_index":index,"tx_id":hex(&id),"tx_header":hex(&h.encode()),"tx_signed":hex(signed),
            "tx_rule_version":h.rule_version,
            "tx_result":{"code":row.code,"detail":row.detail,"fee_paid":row.fee_paid.to_string(),"ru_used":row.ru_used},
        });
        for (field, rows, expected) in [
            ("tx_inclusion", None, Inclusion::Included),
            (
                "tx_paired",
                Some(results[&height].as_slice()),
                Inclusion::Executed(row),
            ),
        ] {
            let bytes = TransactionProof::new(block, &genesis.schedule, index, rows)
                .ok_or("cannot open transaction")?
                .encode();
            let proof = TransactionProof::decode(&bytes).ok_or("transaction codec mismatch")?;
            if proof.verify_signed(&end, ancestry, h, index, signed, rules) != Some((id, expected))
            {
                return Err("signed transaction failed verification".into());
            }
            answer[field] = json!(hex(&bytes));
            answer["tx_signatures_hash"] = json!(hex(&bytes[6..38]));
        }
        let file = output.join(format!("transaction-{height}-{index}-{last}.json"));
        fs::write(file, serde_json::to_vec(&answer)?)?;
    }
    Ok(())
}
