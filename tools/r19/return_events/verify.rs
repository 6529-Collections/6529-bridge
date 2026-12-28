//! Standalone integration test for the validator's dependency-free ethverify-b.
//! The newest header hashes are fixture pins. Neither is an Ethereum trust anchor.
use ethverify_b::{
    hex::{decode, decode_fixed, encode},
    verify_chain, verify_receipt_encodings, verify_transaction_encodings, Fork, Registry,
};
use std::path::{Path, PathBuf};

fn values(dir: &Path, file: &str) -> Vec<Vec<u8>> {
    std::fs::read_to_string(dir.join(file))
        .unwrap()
        .lines()
        .map(|line| decode(line).unwrap())
        .collect()
}

fn check(name: &str, start: u64, pin: &str, accounts: &[[u8; 20]]) {
    let dir = PathBuf::from(std::env::var_os("R19_SCRATCH").unwrap()).join(name);
    let raw = values(&dir, "headers");
    let anchor = decode_fixed(pin).unwrap();
    // The local chain uses the Osaka layout at every test height.
    let schema = *Registry::mainnet()
        .entries()
        .iter()
        .find(|s| s.fork == Fork::Osaka)
        .unwrap();
    let registry = Registry::new(vec![schema], 1_801_209_600).unwrap();
    let verified = verify_chain(&raw, &anchor, &registry).unwrap();
    assert_eq!(verified.len() as u64, 102 - start);
    assert_eq!(
        verified[0].header().parent_hash,
        ethverify_b::keccak256(format!("h{start}").as_bytes())
    );
    let mut report = Vec::new();
    for (i, header) in verified.iter().enumerate() {
        let h = header.header();
        let n = h.number;
        assert_eq!(n, start + 1 + i as u64);
        let txs = values(&dir, &format!("{n}.txs"));
        let receipts = values(&dir, &format!("{n}.receipts"));
        assert_eq!(txs.len(), 2);
        assert!(verify_transaction_encodings(header, &txs[1..]).is_err());
        let txs = verify_transaction_encodings(header, &txs).unwrap();
        let checked = verify_receipt_encodings(header, &receipts).unwrap();
        let logs = checked.logs_of(accounts, Some(&txs)).unwrap();
        report.push(format!(
            "{} {} {} {} {}",
            n,
            h.timestamp,
            encode(header.hash()),
            encode(&h.state_root),
            encode(&h.receipts_root)
        ));
        for log in logs {
            let topics: Vec<_> = log.topics.iter().map(|t| encode(t)).collect();
            report.push(format!(
                "{} {} {} {} {}",
                n,
                log.log_index,
                encode(&log.address),
                encode(&log.data),
                topics.join(" ")
            ));
        }
        assert_eq!(receipts.len(), 2);
        assert!(verify_receipt_encodings(header, &receipts[1..]).is_err());
    }
    let expected = std::fs::read_to_string(dir.join("expected")).unwrap();
    assert_eq!(report.join("\n"), expected);
    // Reject a different chain, even if the last header and its receipts match.
    let mut broken = raw;
    broken[0][0] ^= 1;
    assert!(verify_chain(&broken, &anchor, &registry).is_err());
    println!("verified {name} through block 102 at {pin}");
}

#[test]
fn verify_evm_receipts() {
    check(
        "gateway",
        99,
        "0xabe9b29cd13feaad7462a924699d2fd32e3586e3c434966605e42738e0a830b1",
        &[[1; 20], [3; 20]],
    );
    check(
        "escrow",
        98,
        "0xab0083a5ae871e36284189776b30135bd81857e69ccf7b7ed8b36bfef8a688c2",
        &[[1; 20], [2; 20], [3; 20], [4; 20]],
    );
}
