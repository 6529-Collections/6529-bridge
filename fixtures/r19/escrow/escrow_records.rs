//! Offline fixture for bd0c606, as crates/chain-exec/tests/escrow_records.rs.
//! Synthetic listed contracts and committed heads. No consensus or receipt verification.
use chain_exec::{
    bridge, money,
    typed::{self, Asset, EthInput, EthLine, EthLineOf},
};
use chain_state::{
    State, StateCommitment, StateProof,
    keys::{self, HolderKind},
};
use chain_tx::{
    bridge::{self as b, BridgeContractsKey, BridgeLineKey, kind, status},
    eth_lines::{EthEvent, EthLineRole, EventKind, state},
    hash::{B32, address_word, uint_word},
    rules::Rules,
};
use serde_json::{Value, json};

const REGISTER: [u8; 20] = [1; 20];
const ESCROW: [u8; 20] = [4; 20];
const ALICE: [u8; 20] = [0x11; 20];
const NETWORK: B32 = [7; 32];

fn hex(bytes: &[u8]) -> String {
    format!(
        "0x{}",
        bytes.iter().map(|b| format!("{b:02x}")).collect::<String>()
    )
}

fn head(s: &mut State, number: u64, seq: u64) {
    let mut input = EthInput {
        seq,
        ..Default::default()
    };
    input.head.number = number;
    input.head.timestamp = 1_800_000_000 + number * 12;
    typed::put(s, &keys::eth_input(), &input).unwrap();
}

fn admitted(token: [u8; 20]) -> State {
    admitted_with_rules(token).0
}

pub fn admitted_with_rules(token: [u8; 20]) -> (State, Rules) {
    let mut r = Rules::rule19_devnet(NETWORK);
    r.outbox_value_register = 1;
    r.eth_chain_id = 31337;
    r.outbox_open_register = 2;
    let mut s = State::new();
    head(&mut s, 98, 1);
    for (id, role, account) in [
        (1, EthLineRole::CONSUMPTION_REGISTER, REGISTER),
        (2, EthLineRole::CONSUMPTION_REGISTER, [2; 20]),
        (3, EthLineRole::W6529_GATEWAY, [3; 20]),
        (4, EthLineRole::ASSET_ESCROW, ESCROW),
    ] {
        let line = EthLine {
            account,
            role,
            code_hash: [9; 32],
            rank: 1,
            share: 8,
            state: state::LIVE,
            from_block: 99,
            ..Default::default()
        };
        typed::put(&mut s, &keys::eth_line(id), &line).unwrap();
        typed::put(
            &mut s,
            &keys::eth_line_of(&account),
            &EthLineOf { line: id },
        )
        .unwrap();
    }
    for (i, account, remote_token) in [
        (
            0,
            [3; 20],
            address("0796447d779382afa964583e08e441d3c3a61caa"),
        ),
        (1, ESCROW, token),
    ] {
        let symbol = if token == [0; 20] { *b"wETH" } else { *b"wTST" };
        let mut setting = BridgeLineKey {
            kind: if i == 0 { kind::LOCKED } else { kind::ESCROWED },
            status: status::ACTIVE,
            remote_token,
            cap: 1000,
            min_amount: 1,
            decimals: if i == 0 || token == [0; 20] { 18 } else { 6 },
            symbol_length: 0,
            symbol: [0; 11],
        };
        if i == 1 {
            setting.symbol_length = 4;
            setting.symbol[..4].copy_from_slice(&symbol);
        }
        r.bridge_line_keys[i] = setting;
        r.bridge_contracts_keys[i] = BridgeContractsKey {
            c: [account, [0; 20], [0; 20]],
        };
        assert_eq!(
            bridge::make_line(&mut s, &r, (i + 1) as u16, 100).unwrap(),
            Some(0)
        );
    }
    (s, r)
}

fn event(seq: u128, amount: u128, block: u64) -> EthEvent {
    let sender = address_word(&ALICE);
    let data = [
        uint_word(amount),
        uint_word(2),
        sender,
        uint_word((block + 50_400).into()),
        sender,
    ]
    .concat();
    EthEvent {
        line: 4,
        block_number: block,
        log_index: 0,
        topics: vec![EventKind::Deposited.topic0(), uint_word(seq)],
        data_length: 160,
        data,
    }
}

fn snapshot(s: &State, height: u64) -> Value {
    let (app_state_root, registration_root) = s.roots();
    let fields = StateCommitment {
        network_id: NETWORK,
        rule_version: 19,
        height,
        native_time: 1_800_000_000_000 + height * 1000,
        app_state_root,
        registration_root,
        ..Default::default()
    };
    let proof = |key: Vec<u8>| {
        let p = StateProof {
            header_version: 1,
            header_fields_hash: [0; 32],
            fields: fields.clone(),
            proof: s.prove(&key).unwrap(),
        };
        p.verify(&p.block_root()).unwrap();
        p
    };
    let lid = b::line_id(2);
    let mut row = json!({"blockRoot":hex(&proof(keys::eth_input()).block_root())});
    let records = if height == 100 {
        vec![
            (
                "contractProof",
                keys::bridge_contract(&address_word(&ESCROW)),
            ),
            ("lineProof", keys::bridge_line(&lid)),
            ("ethLineProof", keys::eth_line(4)),
            ("registerProof", keys::eth_line(1)),
        ]
    } else {
        vec![
            ("lineProof", keys::bridge_line(&lid)),
            ("inputProof", keys::eth_input()),
            ("skipProof", keys::bridge_skip(&lid, 0, 2)),
        ]
    };
    for (name, key) in records {
        row[name] = json!(hex(&proof(key).encode()));
    }
    row
}

#[test]
fn escrow_records() {
    let lid = b::line_id(2);
    let mut s = admitted([0; 20]);
    let mut data = json!({"lineId":hex(&lid), "admission":snapshot(&s,100),
                          "token":snapshot(&admitted([6; 20]),100)});
    let eth = b::asset_of(&lid);
    let balance =
        |s: &State| money::balance(s, HolderKind::Address, &address_word(&ALICE), &eth).unwrap();
    data["tokenFlow"] = token_flow();
    head(&mut s, 100, 2);
    let first = event(1, 100, 100);
    assert_eq!(
        bridge::on_escrow(&mut s, &ESCROW, &first, 101).unwrap(),
        "credited"
    );
    assert_eq!(
        bridge::on_escrow(&mut s.fork(), &ESCROW, &first, 101).unwrap(),
        "out of sequence"
    );
    assert_eq!(balance(&s), 100);
    head(&mut s, 50_504, 3);
    data["deadline"] = snapshot(&s, 102);
    let second = event(2, 10, 104);
    let mut in_time = s.fork();
    assert_eq!(
        bridge::on_escrow(&mut in_time, &ESCROW, &second, 103).unwrap(),
        "credited"
    );
    assert_eq!(balance(&in_time), 110);
    head(&mut in_time, 50_505, 4);
    data["credited"] = snapshot(&in_time, 104);
    head(&mut s, 50_505, 4);
    data["pending"] = snapshot(&s, 103);
    let mut delayed = s.fork();
    head(&mut delayed, 50_509, 5);
    data["delayed"] = snapshot(&delayed, 104);
    assert_eq!(
        bridge::on_escrow(&mut s, &ESCROW, &second, 104).unwrap(),
        "skipped 1"
    );
    data["skipped"] = snapshot(&s, 104);
    let refund = EthEvent {
        line: 4,
        block_number: 50_506,
        log_index: 0,
        topics: vec![EventKind::DepositRefunded.topic0(), uint_word(2)],
        data_length: 0,
        data: vec![],
    };
    head(&mut s, 50_506, 5);
    assert_eq!(
        bridge::on_escrow(&mut s, &ESCROW, &refund, 105).unwrap(),
        "skip deleted"
    );
    assert_eq!(
        bridge::on_escrow(&mut s, &ESCROW, &refund, 105).unwrap(),
        "nothing"
    );
    assert_eq!(balance(&s), 100);
    assert_eq!(
        typed::get::<Asset, _>(&s, &keys::asset(&eth))
            .unwrap()
            .issued,
        100
    );
    assert!(bridge::equations(&s).unwrap().is_empty());
    let output = serde_json::to_string_pretty(&data).unwrap() + "\n";
    std::fs::write(std::env::var("ESCROW_RECORDS").unwrap(), output).unwrap();
}

fn address(value: &str) -> [u8; 20] {
    chain_tx::hash::unhex(value).unwrap().try_into().unwrap()
}

// Separate branch with the token instead of ETH. As with the ETH vectors,
// the handler context and finalized input are supplied by the test.
fn token_flow() -> Value {
    use chain_exec::{Block, Params, Signer, handlers::Cx, typed::OutboxEntry};
    use chain_tx::{bridge_ops::BridgeBurn, hash::keccak256, header::TxHeader};
    let mut s = admitted([6; 20]);
    let alice = address("e05fcc23807536bee418f142d19fa0d21bb0cff7");
    let bob = [0x22; 20];
    let lid = b::line_id(2);
    let asset = b::asset_of(&lid);
    let asset_info = typed::get::<Asset, _>(&s, &keys::asset(&asset)).unwrap();
    assert_eq!(asset_info.decimals, 6);
    head(&mut s, 100, 2);
    let mut deposit = event(1, 100, 100);
    let sender = address_word(&alice);
    deposit.data[64..96].copy_from_slice(&sender);
    deposit.data[128..160].copy_from_slice(&sender);
    assert_eq!(
        bridge::on_escrow(&mut s, &ESCROW, &deposit, 101).unwrap(),
        "credited"
    );
    let check = |s: &State, a, b, held, burned| {
        let l = bridge::line(s, &lid).unwrap().unwrap();
        let info = typed::get::<Asset, _>(s, &keys::asset(&asset)).unwrap();
        assert_eq!(
            money::balance(s, HolderKind::Address, &sender, &asset).unwrap(),
            a
        );
        assert_eq!(
            money::balance(s, HolderKind::Address, &address_word(&bob), &asset).unwrap(),
            b
        );
        assert_eq!(bridge::lock_of(s, &lid, &l).unwrap(), held);
        assert_eq!((info.issued, info.burned), (100, burned));
        assert!(bridge::equations(s).unwrap().is_empty());
    };
    check(&s, 100, 0, 0, 0);
    money::debit(&mut s, HolderKind::Address, &sender, &asset, 40).unwrap();
    money::credit_unbound(&mut s, &bob, &asset, 40, 101).unwrap();
    check(&s, 60, 40, 0, 0);
    let mut rules = Rules::rule19_devnet(NETWORK);
    rules.eth_chain_id = 31337;
    rules.outbox_value_register = 1;
    rules.outbox_open_register = 2;
    let cx = Cx {
        header: &TxHeader::default(),
        tx_id: &keccak256(b"test token withdrawal"),
        signer: &Signer::PreIdentity { address: bob },
        block: &Block {
            height: 102,
            time_ms: 1_800_000_000_000,
        },
        params: &Params::lone(rules),
        tdh: &chain_exec::tdh::HeldLists::new(),
        rosters: &chain_exec::consensus::NoRosters,
        meter: &chain_exec::meter::Meter::unlimited(),
        fee: None,
        entry_ordinal: &chain_exec::EntryOrdinal::new(),
        cosigners: &[],
        signer_key: None,
        signed: &[],
    };
    let burn = BridgeBurn {
        line_id: lid,
        amount: 15,
        recipient: address_word(&bob),
    };
    chain_tx::bridge_ops::check_burn(&burn).unwrap();
    bridge::burn(&mut s, &cx, &burn).unwrap();
    check(&s, 60, 25, 15, 0);
    let e = typed::get::<OutboxEntry, _>(&s, &keys::outbox_entry(0)).unwrap();
    let consumed = EthEvent {
        line: 1,
        block_number: 103,
        log_index: 0,
        topics: vec![EventKind::Consumed.topic0()],
        data_length: 128,
        data: [
            address_word(&ESCROW),
            uint_word(0),
            e.entry_id,
            address_word(&[0x33; 20]),
        ]
        .concat(),
    };
    head(&mut s, 103, 3);
    assert_eq!(
        chain_exec::outbox::on_consumed(&mut s, 1, &consumed, 103).unwrap(),
        "executed"
    );
    check(&s, 60, 25, 0, 15);
    json!({"depositData":hex(&deposit.data),"consumedData":hex(&consumed.data),
        "root":hex(&chain_tx::outbox::outbox_root(&[e.entry_id])),
        "notBefore":e.not_before,"expiresAt":e.expires_at})
}
