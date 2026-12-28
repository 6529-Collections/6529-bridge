//! Fixture writer, compiled as a test alongside bridge_seed.
use crate::{
    bridge,
    bridge_seed::{self, counter_hash, deposit, entry, log, set_head, ALICE, BOB, CALLDATA},
    money, outbox,
    typed::{self, EthLine},
    Block,
};
use chain_state::{
    keys::{self, HolderKind::Address},
    State,
};
use chain_tx::{
    bridge as b,
    eth_lines::{EthEvent, EventKind},
    hash::{address_word as addr, hex, keccak256, list_top, tag, uint_word as word, B32},
    outbox as ob,
    rules::Rules,
};
use serde_json::{json, Value as Json};

fn event(s: &State, ev: &EthEvent) -> Json {
    let line: EthLine = typed::get(s, &keys::eth_line(ev.line)).unwrap();
    let mut encoded = vec![];
    ev.encode_into(&mut encoded);
    json!({
        "line": ev.line, "address": hex(&line.account), "blockNumber": ev.block_number,
        "logIndex": ev.log_index, "topics": ev.topics.iter().map(|t| hex(t)).collect::<Vec<_>>(),
        "data": hex(&ev.data), "encoded": hex(&encoded), "leaf": hex(&ev.leaf(&line.account)),
    })
}

fn consume(s: &mut State, events: &mut Json, height: u64, i: u64, name: &str) {
    let e = entry(s, i);
    let ev = log(
        EventKind::Consumed,
        1,
        101 + 2 * i,
        None,
        &[addr(&e.line), word(i.into()), e.entry_id, addr(&[0x33; 20])],
    );
    set_head(s, ev.block_number);
    events[name] = event(s, &ev);
    assert_eq!(outbox::on_consumed(s, 1, &ev, height).unwrap(), "executed");
    assert_eq!(outbox::on_consumed(s, 1, &ev, height).unwrap(), "no match");
}

fn settle(s: &mut State, events: &mut Json, height: u64) {
    consume(s, events, height, 0, "Consumed");
    set_head(s, 102);
    let bob = addr(&BOB);
    let burned = log(
        EventKind::Burned,
        3,
        102,
        Some(1),
        &[word(2), word(15), word(2), bob, bob],
    );
    events["Burned"] = event(s, &burned);
    assert_eq!(
        bridge::gateway_event(s, &[3; 20], &burned, height, true).unwrap(),
        "returned"
    );

    consume(s, events, height, 1, "ConsumedWithdraw");
    set_head(s, 50505);
    let late = deposit(2, 10, 104);
    events["SkippedDeposit"] = event(s, &late);
    assert_eq!(
        bridge::escrow_event(s, &[4; 20], &late, height, true).unwrap(),
        "skipped 1"
    );
    let refund = log(EventKind::DepositRefunded, 4, 50506, Some(2), &[]);
    set_head(s, 50506);
    events["DepositRefunded"] = event(s, &refund);
    assert_eq!(
        bridge::escrow_event(s, &[4; 20], &refund, height, true).unwrap(),
        "skip deleted"
    );
    assert_eq!(
        bridge::escrow_event(s, &[4; 20], &refund, height, true).unwrap(),
        "nothing"
    );
    assert!(bridge::equations(s).unwrap().is_empty());
    let l = bridge::line(s, &b::line_id(1)).unwrap().unwrap();
    assert_eq!(bridge::lock_of(s, &b::line_id(1), &l).unwrap(), 85);
    assert_eq!(money::balance(s, Address, &bob, &l.asset_id).unwrap(), 15);
    let asset = b::asset_of(&b::line_id(2));
    assert_eq!(
        money::balance(s, Address, &addr(&ALICE), &asset).unwrap(),
        60
    );
    assert_eq!(money::balance(s, Address, &bob, &asset).unwrap(), 25);
}

fn proof(s: &State, ids: &[B32], i: usize) -> Json {
    let e = entry(s, i as u64);
    let reg: EthLine = typed::get(s, &keys::eth_line(e.register_line)).unwrap();
    let payload = match e.kind {
        ob::kind::MINT => vec![tag(b::MINT_TAG), e.issuer, word(1), addr(&ALICE), word(100)],
        ob::kind::WITHDRAW => vec![
            tag(b::WITHDRAW_TAG),
            e.issuer,
            word(2),
            addr(&BOB),
            word(15),
        ],
        ob::kind::CALL => vec![
            tag("6529.OutboxCall.v1"),
            addr(&[0x19; 20]),
            addr(&[0x29; 20]),
            counter_hash(),
            word(0),
            word(0),
            word(100_000),
            keccak256(&CALLDATA),
            word(e.prev_expires_at.into()),
        ],
        ob::kind::VOID => {
            let target = entry(s, 2);
            vec![
                tag("6529.OutboxVoid.v1"),
                word(2),
                word(target.seq.into()),
                target.entry_id,
                word(target.prev_expires_at.into()),
            ]
        }
        _ => unreachable!(),
    }
    .concat();
    assert_eq!(keccak256(&payload), e.data_hash);
    let mut level = ids.to_vec();
    let mut pos = i;
    let mut siblings = Vec::new();
    while level.len() > 1 {
        if let Some(other) = level.get(pos ^ 1) {
            siblings.push(hex(other));
        }
        pos >>= 1;
        level = level.chunks(2).map(list_top).collect();
    }
    let root = ob::outbox_root(ids);
    assert_eq!(ob::root_from_top(ids.len() as u64, &level[0]), root);
    json!({
        "index": i, "issuerKind": e.issuer_kind, "issuer": hex(&e.issuer),
        "policyHash": hex(&e.policy_hash), "line": hex(&e.line), "seq": e.seq,
        "kind": e.kind, "dataHash": hex(&e.data_hash), "notBefore": e.not_before,
        "noticeSec": e.notice_sec, "expiresAt": e.expires_at, "origin": hex(&e.origin),
        "register": hex(&reg.account), "registerLine": e.register_line, "entryId": hex(&e.entry_id),
        "payload": hex(&payload), "count": ids.len(), "siblings": siblings, "root": hex(&root)
    })
}

#[test]
fn export() {
    let block = Block {
        height: 100,
        time_ms: 1_800_000_000_000,
    };
    let mut s = State::new();
    let mut r = Rules::rule19_devnet([7; 32]);
    let ids = bridge_seed::seed(&mut s, &block, &mut r);
    let entries: Vec<_> = (0..ids.len()).map(|i| proof(&s, &ids[..=i], i)).collect();
    let later = proof(&s, &ids, 2);
    let mut events = json!({"Deposited": event(&s, &deposit(1,100,100))});
    expiry(&mut s.fork(), block.height + 1);
    settle(&mut s, &mut events, block.height + 1);
    let vectors = json!({
        "networkId": hex(&r.network_id), "destinationChainId": r.eth_chain_id,
        "ruleVersion": r.version, "timeMs": block.time_ms, "height": block.height,
        "testOnlyLineAdmission": true, "assumedNetworkApproval": true,
        "callData": hex(&CALLDATA),
        "networkPolicy": [r.finality_num as u64, r.finality_den as u64, r.floor_num as u64,
            r.floor_den as u64, r.network_slow_num as u64, r.network_slow_den as u64, r.network_delay_ms],
        "entries": entries, "later": later, "events": events
    });
    let data = serde_json::to_string_pretty(&vectors).unwrap() + "\n";
    std::fs::write(std::env::var("R19_OUTBOX_FILE").unwrap(), data).unwrap();
}

// A second branch assumes delivered coverage independently of local elapsed time.
fn expiry(s: &mut State, height: u64) {
    let deadline = entry(s, 0).expires_at;
    assert_eq!(deadline, entry(s, 1).expires_at);
    for (timestamp, result) in [
        (deadline - 1, (ob::settled::PENDING, "S4")),
        (deadline, (ob::settled::GONE, "S5")),
    ] {
        let d = typed::EthDeliver {
            done_number: 50500 + (timestamp == deadline) as u64,
            done_timestamp: timestamp,
            expect: chain_tx::eth_input::no_events(),
            ..Default::default()
        };
        typed::put(s, &keys::eth_deliver(), &d).unwrap();
        for i in [0, 1] {
            assert_eq!(outbox::settle(s, i, height).unwrap(), result);
        }
        assert!(bridge::equations(s).unwrap().is_empty());
    }
    assert_eq!(
        outbox::settle(s, 1, height).unwrap(),
        (ob::settled::GONE, "S1")
    );
    let l = bridge::line(s, &b::line_id(1)).unwrap().unwrap();
    assert_eq!(
        money::balance(s, Address, &addr(&ALICE), &l.asset_id).unwrap(),
        100
    );
    assert_eq!(
        money::balance(s, Address, &addr(&BOB), &b::asset_of(&b::line_id(2))).unwrap(),
        40
    );
}
