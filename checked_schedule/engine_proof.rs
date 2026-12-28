//! Match the ten openings at each recovered tip before and after restart.
use super::*;
use chain_node::read::ports::finalized_record_command;
use std::sync::mpsc;

#[test]
fn openings() {
    run(|driver, expected| {
        let (tx, rx) = mpsc::channel();
        let request = finalized_record_command::<DiskStore>(Box::new(move |value| tx.send(value).unwrap()));
        assert!(matches!(driver.inboxes().api.push(Peer::Own, request), Pushed::Queued));
        drain(driver);
        assert_eq!(rx.try_recv().unwrap().as_deref(), expected);
        let Some(bytes) = expected else { return };
        let record = chain_block::finalized::Record::decode(bytes).unwrap();
        let input = PathBuf::from(env::var_os("STREAM_DIR").unwrap());
        let load = |name: &str| serde_json::from_slice::<Value>(&fs::read(input.join(name)).unwrap()).unwrap();
        let header = load("header.json");
        let data = load(&format!("{}.json", record.header.slot));
        let b = |name: &str| unhex(header[name].as_str().unwrap()).unwrap();
        let mut keys = vec![
            ("absent", vec![1, 2], b("absentWallet")),
            ("binding", vec![1, 2], b("wallet")),
            ("bindingB", vec![1, 2], b("walletB")),
            ("principal", vec![1, 1], b("principal")),
            ("principalB", vec![1, 1], b("principalB")),
            ("finality", vec![12, 26], vec![]),
            ("meta", vec![0, 1], vec![]),
            ("tdhDay", vec![13, 3], 20772u32.to_be_bytes().to_vec()),
        ];
        for (name, code, category) in [("nic", 2u8, 0u8), ("rep", 1, 255)] {
            let mut suffix = b("principal");
            suffix.push(code);
            suffix.extend([category; 32]);
            keys.push((name, vec![7, 4, 1], suffix));
        }
        let state = driver.chain().store().finalized_state();
        for (name, mut key, suffix) in keys {
            key.extend(suffix);
            let proof = record.state_proof(state, &key).unwrap().encode();
            assert_eq!(hex(&proof), data["proofs"][name], "opening {name}");
            assert_eq!(record.membership(&key, &proof), Some(name != "absent"));
            assert_eq!(record.membership(&key, &proof[..proof.len() - 1]), None);
        }
    });
}
