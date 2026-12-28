//! A chain-node integration test on the public validator. See replay.py.
//! Ethereum finality is assumed. The optional receipt run uses the pinned
//! synthetic headers and logs checked by the ethverify-b test.
mod escrow;
mod escrow_records;
mod gateway;

use ::keys::{bls::SecretKey, chain_signer::ChainSigner};
use chain_exec::{
    attest::AttestCx,
    bridge,
    consensus::{roster, RosterEntry, RosterLists},
    eth::{events, head, lines},
    typed, ExecError, Params,
};
use chain_node::{
    bls::{KeysBls, KeysSigSum},
    driver::eth_attest::{record_and_lines, Added, EthPool, EthReading, EthSigner, Finalized, NotDue},
};
use chain_state::{keys, state::StateScan, store::FileStore};
use chain_tx::{
    bridge::line_id,
    eth_input::EthHead,
    eth_lines::{self, Log},
    hash::{address_word, hex, unhex, unhex32},
    rules::DAY_MS,
};
use gateway::world::{addr, head_of, Events, World, ALICE};
use std::path::PathBuf;

fn scratch() -> PathBuf {
    PathBuf::from(std::env::var_os("R19_SCRATCH").unwrap())
}

fn with_receipts() -> bool {
    std::env::var("R19_RECEIPTS").unwrap() == "1"
}

fn input_head(route: &str, number: u64, timestamp: u64) -> EthHead {
    if !with_receipts() {
        return head_of(number, timestamp);
    }
    let file = std::fs::read(scratch().join(route).join("heads.json")).unwrap();
    let rows: Vec<serde_json::Value> = serde_json::from_slice(&file).unwrap();
    let row = rows.iter().find(|r| r["number"] == number).unwrap();
    assert_eq!(row["timestamp"], timestamp);
    let field = |name: &str| unhex32(row[name].as_str().unwrap()).unwrap();
    EthHead {
        number,
        timestamp,
        hash: field("hash"),
        state_root: field("stateRoot"),
        receipts_root: field("receiptsRoot"),
    }
}

fn capture(json: &str) -> Vec<Log> {
    let logs: Vec<serde_json::Value> = serde_json::from_str(json).unwrap();
    logs.iter()
        .map(|l| Log {
            account: unhex(l["address"].as_str().unwrap()).unwrap().try_into().unwrap(),
            block_number: l["blockNumber"].as_u64().unwrap(),
            log_index: l["logIndex"].as_u64().unwrap().try_into().unwrap(),
            topics: l["topics"]
                .as_array()
                .unwrap()
                .iter()
                .map(|t| unhex32(t.as_str().unwrap()).unwrap())
                .collect(),
            data: unhex(l["data"].as_str().unwrap()).unwrap(),
        })
        .collect()
}

struct Reading {
    head: EthHead,
    logs: Option<Vec<Log>>,
}

impl EthReading for Reading {
    fn finalized(&self) -> Option<Finalized> {
        Some(Finalized {
            chain_id: 31337,
            class: 2,
            number: self.head.number,
        })
    }
    fn head(&self, number: u64) -> Option<EthHead> {
        (number == self.head.number).then_some(self.head)
    }
    fn logs(&self, from: u64, to: u64, accounts: &[[u8; 20]]) -> Option<Vec<Log>> {
        assert_eq!((from, to), (self.head.number - 1, self.head.number));
        let logs = self.logs.as_ref()?;
        assert!(logs
            .iter()
            .all(|l| accounts.contains(&l.account) && (from..=to).contains(&l.block_number)));
        Some(logs.clone())
    }
}

struct Roster(Vec<RosterEntry>);

impl RosterLists for Roster {
    fn len(&self, _: u32) -> Result<u32, ExecError> {
        Ok(self.0.len() as u32)
    }
    fn entry(&self, _: u32, i: u32) -> Result<RosterEntry, ExecError> {
        Ok(self.0[i as usize])
    }
}

// Distinct synthetic keys for the two alternative histories.
fn attest(w: &mut World, seed: u8, reading: Reading) -> Events {
    let round = (w.now / DAY_MS) as u32;
    let read = record_and_lines(&w.s, &w.r).unwrap();
    let duty = EthSigner::default();
    let mut original = w.r.clone();
    original.eth_known_until = 1_799_971_200;
    assert_eq!(
        duty.due_on(&read, &original, &reading, round, w.now),
        Err(NotDue::KnownUntil {
            number: reading.head.number
        })
    );

    let missing = Reading {
        head: reading.head,
        logs: None,
    };
    assert!(matches!(
        duty.due_on(&read, &w.r, &missing, round, w.now),
        Err(NotDue::LogsNotHeld { .. })
    ));
    let input = w.events_of(reading.head.number, reading.logs.as_ref().unwrap());

    let mut pool = EthPool::default();
    let mut entries = Vec::new();
    for i in 0..4 {
        let key = SecretKey::from_ikm(&[seed + i; 32]).unwrap();
        let pubkey = key.public_key().to_bytes();
        let key_id = ::keys::digests::key_id(&pubkey);
        let dir = scratch().join(format!("signer-{}", seed + i));
        std::fs::create_dir(&dir).unwrap();
        let signer = ChainSigner::open(&dir, key, w.r.network_id).unwrap();
        let claim = EthSigner::default()
            .due_on(&read, &w.r, &reading, round, w.now)
            .unwrap();
        assert_eq!(claim.events_root, eth_lines::root_of(&input));
        let sig = signer
            .sign_eth_head(w.r.eth_chain_id, round, &claim.attest_root(), claim.source_class)
            .unwrap();
        assert_eq!(pool.add(claim, key_id, sig.to_bytes()), Added::New);
        entries.push(RosterEntry {
            key_id,
            pubkey,
            account: [i + 1; 32],
            weight: 25,
            first: false,
            active: true,
        });
    }
    entries.sort_by_key(|e| e.key_id);
    let top = roster::top_of(&entries).unwrap();
    let record = typed::Roster {
        top,
        roster_root: roster::root(round, 4, &top, 100, 100, 0),
        keys: 4,
        accounts: 4,
        w: 100,
        x: 100,
        ..Default::default()
    };
    roster::verify_list(round, &record, &entries).unwrap();
    typed::put(&mut w.s, &keys::roster(round), &record).unwrap();
    let keys = Roster(entries);
    let bls = KeysBls::new();
    let items = pool.pick(&w.s, &keys, &w.r, round, w.now, &KeysSigSum, &bls);
    assert_eq!(items.len(), 1);
    let params = Params::new(w.r.clone());
    let cx = AttestCx {
        params: &params,
        time_ms: w.now,
        bls: &bls,
        rosters: &keys,
    };
    let ran = head::apply_items(&mut w.s, &items, &cx).unwrap().unwrap();
    assert!(ran.items[0].committed);
    assert_eq!(ran.items[0].weight, 100);
    for leaf in ran.leaves {
        w.acc.push(leaf);
    }
    assert_eq!(w.head(), reading.head);
    println!("attested {} event(s), root {}", input.len(), hex(&items[0].events_root));
    input
}

// Persist the complete application state, close its store and read it back.
// The two list accumulators and the rule profile remain in memory.
fn restart(w: &mut World, height: u64) {
    let dir = scratch().join(format!("state-{height}"));
    let mut store = FileStore::open(&dir).unwrap();
    let diff =
        w.s.range(&[], None, usize::MAX)
            .unwrap()
            .into_iter()
            .map(|(k, v)| (k, Some(v)))
            .collect();
    store.commit(height, &diff).unwrap();
    drop(store);
    let reopened = FileStore::open(&dir).unwrap();
    assert_eq!(reopened.height(), Some(height));
    assert_eq!(reopened.state().roots(), w.s.roots());
    w.s = reopened.state().fork();
}

fn check(w: &World, locker: u128, locked: u128, returned: u128) {
    let line = w.bline(1);
    let balance = |account| w.balance(keys::HolderKind::Address, &address_word(&account), &line.asset_id);
    assert_eq!(balance(addr(ALICE)), locker);
    assert_eq!(balance([0x22; 20]), returned);
    assert_eq!(bridge::lock_of(&w.s, &line_id(1), &line).unwrap(), locked);
    assert_eq!(locker + locked + returned, 1000);
    assert!(bridge::equations(&w.s).unwrap().is_empty());
}

#[test]
fn replay_evm_logs() {
    println!("gateway");
    gateway_roundtrip();
    println!("escrow");
    escrow::roundtrip();
}

fn profile(w: &mut World) {
    assert_eq!(w.r.eth_known_until, 1_799_971_200);
    w.r.eth_known_until = 1_801_209_600;
    w.r.eth_grid_blocks = 2;
    w.r.eth_attest_window = 1;
    w.r.eth_start = chain_tx::rules::EthStart {
        number: w.head().number,
        hash: w.head().hash,
        timestamp: w.head().timestamp,
    };
    for index in w.listed().iter().map(|l| l.line) {
        let l = w.line(index);
        w.r.eth_line_params[usize::from(index - 1)] = eth_lines::EthLineParam {
            account: l.account,
            code_hash: l.code_hash,
            role: l.role,
            rank: l.rank,
            share: l.share,
            last_block: 0,
        };
    }
    assert_eq!(w.r.bridge_family_faults_test_only(), Vec::<String>::new());
    assert_eq!(w.r.faults(), Vec::<String>::new());
}

fn gateway_roundtrip() {
    let mut w = gateway::start();
    profile(&mut w);
    let mut logs = capture(include_str!("logs.json"));
    let limits: Vec<_> = logs.drain(..2).collect();
    let h = input_head("gateway", 100, 1_800_000_000);
    let initial = w.events_of(h.number, &limits);
    w.commit_head(&h, &eth_lines::root_of(&initial)).unwrap();
    let reports = eth_lines::item_for(h.number, &initial, 0, 2048).unwrap();
    assert_eq!(w.apply(&reports).unwrap().handled, [(3, "cap"), (3, "minimum")]);
    assert_eq!(gateway::lock(&mut w, 100), Ok((1, 0)));
    let entry = typed::get::<typed::OutboxEntry, _>(&w.s, &keys::outbox_entry(0)).unwrap();
    assert_eq!(entry.expires_at, 1_800_604_800);
    let fixture: serde_json::Value = serde_json::from_str(include_str!("gateway.json")).unwrap();
    let mint = &fixture["mint"];
    let proof = chain_state::proof::StateProof::decode(&unhex(mint["proof"].as_str().unwrap()).unwrap()).unwrap();
    proof
        .verify(&unhex32(mint["blockRoot"].as_str().unwrap()).unwrap())
        .unwrap();
    assert_eq!(proof.proof.state_key, keys::bridge_line(&line_id(1)));
    if with_receipts() {
        // The receipt header at 100 replaces the original placeholder.
        // Only the outbox claim is shared with the fixed EVM proof here.
        assert_ne!(proof.fields.eth_input_root, w.input_root());
        assert_ne!(proof.fields.app_state_root, w.s.roots().0);
    } else {
        assert_eq!(
            (proof.fields.app_state_root, proof.fields.registration_root),
            w.s.roots()
        );
        assert_eq!(proof.fields.eth_input_root, w.input_root());
    }
    assert_eq!(proof.fields.outbox_root, chain_tx::outbox::root_of(&w.outbox));
    assert_eq!(logs.len(), 2);
    assert_eq!((logs[0].block_number, logs[1].block_number), (101, 102));
    assert_eq!(&logs[0].data[64..96], &entry.entry_id);
    // One attested range covers minting before expiry and burning at expiry.
    assert_eq!(w.top(), 102);
    w.now = entry.expires_at * 1000 + u64::from(w.r.eth_min_age_ms) + 60_000;
    assert!(w.refund(1).is_err());
    check(&w, 900, 100, 0);

    // Counterfactual: no mint. Only delivered coverage reaches expiry.
    let mut empty = gateway::world::copy_of(&w);
    let mut other = head_of(102, entry.expires_at);
    other.hash = [0xaa; 32];
    other.receipts_root = [0xbb; 32];
    attest(
        &mut empty,
        11,
        Reading {
            head: other,
            logs: Some(vec![]),
        },
    );
    assert_eq!(
        lines::eth_delivered_line(&empty.s, 1).unwrap().unwrap().timestamp,
        entry.expires_at
    );
    empty.refund(1).unwrap();
    assert!(empty.refund(1).is_err());
    check(&empty, 1000, 0, 0);

    let input = attest(
        &mut w,
        21,
        Reading {
            head: input_head("gateway", 102, entry.expires_at),
            logs: Some(logs),
        },
    );
    assert_eq!(input.len(), 2);
    restart(&mut w, 101);
    assert_eq!(lines::eth_delivered_line(&w.s, 1).unwrap().unwrap().number, 100);
    assert!(!events::head_rule_8(&w.s).unwrap());
    assert!(w.refund(1).is_err());
    check(&w, 900, 100, 0);
    let first = eth_lines::item_for(102, &input, 0, 320).unwrap();
    let second = eth_lines::item_for(102, &input, 1, 320).unwrap();
    let mut altered = first.clone();
    altered.events[0].data[64] ^= 1;
    let before = w.s.roots();
    assert_eq!(
        w.apply(&second).unwrap_err(),
        (u64::from(chain_tx::codes::ETH_EVENTS_HEAD), 3)
    );
    assert_eq!(
        w.apply(&altered).unwrap_err(),
        (u64::from(chain_tx::codes::ETH_EVENTS_LINK), 0)
    );
    assert_eq!(w.s.roots(), before);
    assert_eq!(w.apply(&first).unwrap().handled, [(1, "executed")]);
    restart(&mut w, 102);
    assert_eq!(w.bline(1).executed, 100);
    assert!(!events::head_rule_8(&w.s).unwrap());
    assert!(w.apply(&first).is_err());
    assert!(w.refund(1).is_err());
    check(&w, 900, 100, 0);
    assert_eq!(w.apply(&second).unwrap().handled, [(3, "returned")]);
    restart(&mut w, 103);
    assert!(events::head_rule_8(&w.s).unwrap());
    assert_eq!(lines::eth_delivered_line(&w.s, 1).unwrap().unwrap().number, 102);
    assert!(w.apply(&second).is_err());
    assert!(w.refund(1).is_err());
    check(&w, 900, 85, 15);
    println!(
        "executed 100, returned 15, locked 85, input root {}",
        hex(&w.input_root())
    );
}
