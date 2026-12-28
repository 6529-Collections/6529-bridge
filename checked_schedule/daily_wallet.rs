//! Synthetic daily wallet list opening only. Requires a separately
//! authenticated daily cycle root. No chain state or finality proof.

use commit::{hex32, tdh::WalletLeaf, tree};
use node_api::network::NetworkParams;
use node_compute::{dual::dual_run, faults::Perturb, synthetic::SyntheticChain};
use protocol::messages::DualRun;
use serde_json::json;
use std::{env, fs, path::PathBuf};
use tdh_core::types::Address;

#[test]
fn daily_wallet() {
    let output = PathBuf::from(env::var_os("DAILY_OPENINGS").expect("new output directory"));
    fs::create_dir(&output).unwrap();
    let network = NetworkParams::devnet("trial18").unwrap();
    let chain = SyntheticChain::new(6529, 20745, 20766).unwrap();
    let wallet = Address::parse("0xbbdbf9736bc3784f5dea8fa8ffe6363bfeca2127").unwrap();
    let mut first_six = Vec::new();
    for day in 20745..=20761 {
        let input = chain.input(day).unwrap();
        let check = dual_run(&input, day, &network.network_id, network.sinks(), Perturb::None, None).unwrap();
        assert_eq!(check.report.outcome, DualRun::Agreed);
        assert_eq!(check.difference_count, 0);

        let h = check.core.header;
        let entries = check.core.export.wallet_leaves;
        assert_eq!(h.cycle_day, day);
        assert_eq!(h.wallet_count as usize, entries.len());
        assert!(entries.windows(2).all(|w| w[0].wallet < w[1].wallet));
        let index = entries.binary_search_by_key(&wallet, |w| w.wallet).unwrap();
        let item = &entries[index];
        let hashes: Vec<_> = entries.iter().map(WalletLeaf::hash).collect();
        assert_eq!(tree::root("6529.TdhWalletRoot.v1", &hashes), h.wallet_root);
        let siblings = tree::proof(&hashes, index);
        assert!(tree::verify(&item.hash(), index as u64, u64::from(h.wallet_count), &siblings, &tree::top(&hashes)));
        if day <= 20750 {
            first_six.push(item.wallet_tdh);
        }
        let proof = json!({
            "network": hex32(&network.network_id),
            "day": day,
            "root": hex32(&h.root(&network.network_id)),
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
            "wallet": item.wallet.to_string(),
            "standing": {
                "cid": hex32(&item.cid),
                "identityTDH": item.identity_tdh,
                "walletTDH": item.wallet_tdh,
                "walletCount": item.wallet_count
            },
            "index": index,
            "siblings": siblings.iter().map(hex32).collect::<Vec<_>>()
        });
        fs::write(output.join(format!("{day}.json")), serde_json::to_vec(&proof).unwrap()).unwrap();
    }
    assert_eq!(first_six, [10028, 10560, 8930, 9268, 11011, 11442]);
}
