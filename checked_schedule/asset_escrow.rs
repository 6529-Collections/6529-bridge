// Signed ETH heads and events for the checked asset history. Only the
// synthetic Ethereum observations are supplied. The validator owns state.
use super::*;
use chain_tx::{
    bridge::{asset_of, line_id},
    bridge_ops::BridgeBurn,
    eth_input::{EthHead, no_events},
    eth_lines::{EthEvent, EthEvents, EventKind, events_root},
    hash::{address_word as addr, uint_word as word},
    ops::BalanceTransfer,
};

pub(super) fn push_head(
    c: &Chain,
    signers: &Signers,
    slot: u64,
    body: &mut propose::Contents,
    number: u64,
    state_root: B32,
    events_root: B32,
) {
    let round = c.sched.cycle_day(slot).unwrap() as u32;
    let head = EthHead {
        number,
        hash: keccak256(&number.to_be_bytes()),
        state_root,
        receipts_root: chain_tx::eth_proof::empty_trie(),
        timestamp: T0 / 1000 + slot * 3600 - 1800,
    };
    let mut item = chain_exec::eth::head::EthHeadAttest {
        head,
        events_root,
        round,
        source_class: 1,
        signers: vec![63],
        aggregate: [0; 96],
    };
    let signatures = c
        .list(round)
        .iter()
        .map(|e| signers[&e.key_id].sign_eth_head(31337, round, &item.attest_root(), 1).unwrap())
        .collect::<Vec<_>>();
    item.aggregate = aggregate(&signatures.iter().collect::<Vec<_>>()).unwrap().to_bytes();
    body.system.push(item.system_item());
}

fn log(
    line: u16,
    block_number: u64,
    log_index: u32,
    kind: EventKind,
    indexed: Option<u128>,
    words: &[B32],
) -> EthEvent {
    let mut topics = vec![kind.topic0()];
    if let Some(value) = indexed {
        topics.push(word(value));
    }
    let data = words.concat();
    EthEvent { line, block_number, log_index, topics, data_length: data.len() as u32, data }
}

fn deposits() -> Vec<EthEvent> {
    let sender = addr(&validator(3).address());
    vec![
        log(3, 78, 1, EventKind::LimitSet, Some(3), &[word(1000)]),
        log(3, 78, 2, EventKind::LimitSet, Some(5), &[word(1)]),
        log(4, 79, 1, EventKind::LimitSet, Some(1), &[word(1000)]),
        log(4, 79, 2, EventKind::LimitSet, Some(5), &[word(1)]),
        log(4, 80, 0, EventKind::Deposited, Some(1), &[word(100), word(2), sender, word(50480), sender]),
    ]
}

fn settlement(c: &Chain, mint: bool) -> Vec<EthEvent> {
    let consumed = |i, block| {
        let entry = typed::get::<typed::OutboxEntry, _>(&c.state, &state_keys::outbox_entry(i)).unwrap();
        log(
            1,
            block,
            0,
            EventKind::Consumed,
            None,
            &[addr(&entry.line), word(i.into()), entry.entry_id, addr(&[0x33; 20])],
        )
    };
    let owner = addr(&[0x22; 20]);
    if !mint {
        return vec![consumed(1, 129)];
    }
    vec![consumed(0, 97), log(3, 100, 1, EventKind::Burned, Some(1), &[word(2), word(15), word(2), owner, owner])]
}

fn emitter(e: &EthEvent) -> [u8; 20] {
    [e.line as u8; 20]
}
fn event_json(e: &EthEvent) -> Value {
    let account = emitter(e);
    let mut encoded = Vec::new();
    e.encode_into(&mut encoded);
    json!({"line":e.line,"address":hex(&account),"blockNumber":e.block_number,"logIndex":e.log_index,
        "topics":e.topics.iter().map(|x|hex(x)).collect::<Vec<_>>(),"data":hex(&e.data),"encoded":hex(&encoded),
        "leaf":hex(&e.leaf(&account))})
}

pub(super) fn escrow_inputs(c: &Chain, signers: &Signers, slot: u64, body: &mut propose::Contents) {
    let recipient = addr(&validator(4).address());

    if matches!(slot, 450 | 465 | 466 | 467 | 468 | 481 | 482) {
        let (number, events) = match slot {
            450 => (64, vec![]),
            465 | 466 => (96, deposits()),
            467 | 468 => (128, settlement(c, true)),
            _ => (160, settlement(c, false)),
        };
        if matches!(slot, 466 | 468 | 482) {
            body.system.push(EthEvents { number, events, first: 0, rest: no_events() }.system_item());
        } else {
            let leaves = events.iter().map(|e| e.leaf(&emitter(e))).collect::<Vec<_>>();
            push_head(c, signers, slot, body, number, keccak256(&account_trie().0), events_root(&leaves));
        }
    }
    let op = match slot {
        467 => Op::BalanceTransfer(BalanceTransfer {
            asset_id: asset_of(&line_id(2)),
            amount: 40,
            recipient_kind: 2,
            recipient,
            memo: ZERO32,
        }),
        468 => Op::BridgeBurn(BridgeBurn { line_id: line_id(2), amount: 15, recipient }),
        _ => return,
    };
    body.txs.push(tx(if slot == 467 { 3 } else { 4 }, ZERO32, op, slot, 1));
}

pub(super) fn escrow_check(c: &Chain, _signers: &Signers, slot: u64, b: &mut Value) {
    if !(466..=482).contains(&slot) {
        return;
    }
    let asset = asset_of(&line_id(2));
    let balance = |i| {
        chain_exec::money::balance(&c.state, state_keys::HolderKind::Address, &addr(&validator(i).address()), &asset)
            .unwrap()
    };
    let info = typed::get::<typed::Asset, _>(&c.state, &state_keys::asset(&asset)).unwrap();
    let line = chain_exec::bridge::line(&c.state, &line_id(2)).unwrap().unwrap();
    let held = chain_exec::bridge::lock_of(&c.state, &line_id(2), &line).unwrap();
    let amounts = (balance(3), balance(4), held, info.burned);
    assert_eq!(info.issued, 100);
    assert_eq!(
        amounts,
        match slot {
            466 => (100, 0, 0, 0),
            467 => (60, 40, 0, 0),
            482 => (60, 25, 0, 15),
            _ => (60, 25, 15, 0),
        }
    );
    assert!(chain_exec::bridge::equations(&c.state).unwrap().is_empty());
    if matches!(slot, 466 | 467 | 468 | 472 | 482) {
        b["escrow"] =
            json!({"depositor":amounts.0,"recipient":amounts.1,"held":held,"issued":info.issued,"burned":info.burned});
    }
    if matches!(slot, 466 | 468 | 482) {
        let raw = chain_tx::hash::unhex(b["system"][0].as_str().unwrap()).unwrap();
        assert_eq!(raw[..2], [0, 5]);
        let events = EthEvents::decode_body(&mut chain_tx::schema::Reader::new(&raw[2..])).unwrap();
        b["events"] = json!(events.events.iter().map(event_json).collect::<Vec<_>>());
    }
    if slot == 468 {
        let entry = typed::get::<typed::OutboxEntry, _>(&c.state, &state_keys::outbox_entry(1)).unwrap();
        assert_eq!(entry.kind, 4);
        assert_eq!(hex(&entry.origin), b["txs"][0]["id"]);
    }
    if matches!(slot, 468 | 472 | 482) {
        let locked = chain_exec::bridge::line(&c.state, &line_id(1)).unwrap().unwrap();
        assert_eq!(chain_exec::bridge::lock_of(&c.state, &line_id(1), &locked).unwrap(), 85);
        assert_eq!((locked.executed, locked.in_), (100, 15));
        assert_eq!(
            chain_exec::money::balance(&c.state, state_keys::HolderKind::Address, &addr(&[0x22; 20]), &locked.asset_id)
                .unwrap(),
            15
        );
        let exists = |i| chain_state::records::exists(&c.state, &state_keys::outbox_entry(i)).unwrap();
        assert!(!exists(0));
        assert_eq!(exists(1), slot != 482);
        assert_eq!(line.executed, if slot == 482 { 15 } else { 0 });
    }
}
