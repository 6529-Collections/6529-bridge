//! Recompute synthetic devnet wallets under TdhDay. This test never opens a
//! node, accepts a checkpoint, or concludes that any day became final.

use chain_block::finalized::Record as Checkpoint;
use chain_exec::{
    tdh::{self, TdhLeaf},
    typed::{self, Meta, Record, TdhDay},
};
use chain_node::engine::daily::derive::{own_day_on, Computed, DevnetTdh, Prev};
use chain_state::{keys, records, StateProof};
use chain_tx::{
    hash::{hex, unhex, B32},
    ids::DAILY_NETWORK_ID,
};
use commit::{hex32, tree};
use node_api::network::NetworkParams;
use node_compute::{dual::dual_run, faults::Perturb, synthetic::SyntheticChain};
use protocol::messages::DualRun;
use serde::Deserialize;
use serde_json::{json, Value};
use std::{env, fs, path::PathBuf};
use tdh_core::types::Address;

const FIRST: u32 = 20745;
const ACTIVATION: u32 = FIRST + 1;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Bundle {
    record: String,
    proofs: Vec<Claim>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Claim {
    key: String,
    member: bool,
    state_proof: String,
}

// The independent pin authorizes the block root alone. No signing key or
// finality certificate is inferred from a checkpoint's embedded header.
fn observation() -> Option<(u32, Vec<u8>, B32)> {
    let path = env::var_os("BLOCK_BUNDLE")?;
    let expected = commit::parse32(&env::var("BLOCK_ROOT").expect("independent block root")).unwrap();
    let bundle: Bundle = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    let encoded = unhex(&bundle.record).unwrap();
    let record = Checkpoint::decode(&encoded).expect("local checkpoint");
    assert_eq!(record.root, expected);
    assert_eq!(record.encode(), encoded);
    assert!((2..=4).contains(&bundle.proofs.len()));
    let mut seen = std::collections::BTreeSet::new();
    for claim in &bundle.proofs {
        let key = unhex(&claim.key).unwrap();
        let proof = unhex(&claim.state_proof).unwrap();
        assert_eq!(record.membership(&key, &proof), Some(claim.member));
        assert!(seen.insert(key));
    }
    let value = |i: usize, key: Vec<u8>| {
        let claim = &bundle.proofs[i];
        assert_eq!(unhex(&claim.key).unwrap(), key);
        let proof = StateProof::decode(&unhex(&claim.state_proof).unwrap()).unwrap();
        proof.proof.value.expect("member required")
    };
    let day = typed::from_value::<Meta>(&value(0, keys::meta())).unwrap().tdh_cycle_current;
    assert!((ACTIVATION..=20761).contains(&day));
    Some((day, value(1, keys::tdh_day(day)), record.commitment.tdh_export_hash))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Seat {
    wallet: String,
    rank: u32,
}

fn seats() -> Vec<([u8; 20], u32)> {
    let input = env::var_os("BLOCK_SEATS").expect("public test seat list");
    let rows: [Seat; 6] = serde_json::from_slice(&fs::read(input).unwrap()).unwrap();
    let mut out = Vec::new();
    for (i, row) in rows.iter().enumerate() {
        assert_eq!(row.rank, i as u32 + 1);
        let wallet = Address::parse(&row.wallet).unwrap().0;
        assert_ne!(wallet, [0; 20]);
        out.push((wallet, row.rank));
    }
    out
}

fn openings(seats: &[([u8; 20], u32)], leaves: &[TdhLeaf], h: &TdhDay) -> Vec<Value> {
    assert!(leaves.windows(2).all(|w| w[0].wallet < w[1].wallet));
    assert_eq!(leaves.len(), h.wallet_count as usize);
    assert_eq!(tdh::wallet_root(leaves), h.wallet_root);
    let hashes: Vec<_> = leaves.iter().map(TdhLeaf::hash).collect();
    let top = tree::top(&hashes);
    assert_eq!(tree::root("6529.TdhWalletRoot.v1", &hashes), h.wallet_root);
    let mut rows = Vec::new();
    for &(wallet, rank) in seats {
        let index = leaves.binary_search_by_key(&wallet, |w| w.wallet).unwrap();
        let item = &leaves[index];
        assert_eq!(item.wallet_count, 1);
        assert_eq!(item.wallet_tdh, item.identity_tdh);
        let siblings = tree::proof(&hashes, index);
        assert!(tree::verify(&item.hash(), index as u64, u64::from(h.wallet_count), &siblings, &top));
        rows.push(json!({
            "rank": rank,
            "wallet": hex(&wallet),
            "standing": {
                "cid": hex32(&item.cid),
                "identityTDH": item.identity_tdh,
                "walletTDH": item.wallet_tdh,
                "walletCount": item.wallet_count
            },
            "index": index,
            "siblings": siblings.iter().map(hex32).collect::<Vec<_>>()
        }));
    }
    rows
}

#[test]
fn block_wallet() {
    let observation = observation();
    let seats = seats();
    let remap = DevnetTdh::new(seats.iter().map(|&(wallet, rank)| (vec![wallet], rank)).collect()).unwrap();
    let output = PathBuf::from(env::var_os("BLOCK_OPENINGS").expect("new output directory"));
    fs::create_dir(&output).unwrap();
    // Only the dual replay of the original export uses the devnet's ID.
    // The remapped day below uses the chain's fixed DAILY_NETWORK_ID.
    let network = NetworkParams::devnet(&env::var("BLOCK_DEVNET").expect("devnet name")).unwrap();
    let chain = SyntheticChain::new(6529, FIRST, 20766).unwrap();
    let mut previous = Vec::new();
    for day in FIRST..=20761 {
        let input = chain.input(day).unwrap();
        let check = dual_run(&input, day, &network.network_id, network.sinks(), Perturb::None, None).unwrap();
        assert_eq!(check.report.outcome, DualRun::Agreed);
        assert_eq!(check.difference_count, 0);
        let computed = Computed {
            header: &check.core.header,
            export: &check.core.export,
            events: &check.core.input.delegation_events,
            registry: input.registry(),
            prev_cutoff: input.previous_cutoff().unwrap().number(),
        };
        // There is no earlier applied list on the first chain day. The
        // preceding replay day is diagnostic only. The grant roster uses a
        // separate list with one unit per wallet at genesis.
        let prev = if day <= ACTIVATION { Prev::FirstDay } else { Prev::Day(&previous) };
        let own = own_day_on(&computed, prev, Some(&remap)).unwrap();
        let h = own.item;
        assert_eq!(h.cycle_day, day);
        let record = h.record();
        let encoded = records::encode_value(TdhDay::FAMILY, record.to_fields()).unwrap();
        assert_eq!(typed::from_value::<TdhDay>(&encoded).unwrap(), record);
        assert_eq!(encoded.len(), 284);
        assert_eq!(&encoded[4..], &h.encode()[4..]);
        if let Some((_, value, root)) = observation.as_ref().filter(|(d, _, _)| *d == day) {
            assert_eq!(value, &encoded);
            assert_eq!(*root, h.daily_cycle_root());
        }
        let proofs = openings(&seats, &own.lists.leaves, &record);
        let row = json!({
            "network": hex32(&DAILY_NETWORK_ID),
            "day": day,
            "beforeActivation": day < ACTIVATION,
            "dayValue": hex(&encoded),
            "root": hex32(&h.daily_cycle_root()),
            "boundary": h.boundary,
            "tdhRuleId": hex32(&h.tdh_rule_id),
            "cutoff": h.cutoff_number,
            "block": hex32(&h.cutoff_hash),
            "cutoffTime": h.cutoff_timestamp,
            "walletRoot": hex32(&h.wallet_root),
            "walletCount": h.wallet_count,
            "identityCount": h.identity_count,
            "tdh": h.total_tdh,
            "tokenRoot": hex32(&h.token_root),
            "tokenCount": h.token_count,
            "openings": proofs
        });
        fs::write(output.join(format!("{day}.json")), serde_json::to_vec(&row).unwrap()).unwrap();
        previous = own.lists.leaves;
    }
}
