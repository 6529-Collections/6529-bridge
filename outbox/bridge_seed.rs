//! Test module for chain-exec. No network or finalized block is assumed.
use crate::{
    bridge,
    handlers::{r19_bridge::run_network, Cx},
    money, outbox,
    typed::{self, EthInput, EthLine, EthLineOf, OutboxEntry},
    Block, Params, Signer,
};
use chain_state::{
    keys::{self, HolderKind::Address},
    State,
};
use chain_tx::{
    bridge::{self as b, BridgeContractsKey, BridgeLineKey},
    bridge_ops::{check_burn, check_lock, BridgeBurn, BridgeLock},
    eth_lines::{state, EthEvent, EthLineRole as Role, EventKind},
    hash::{address_word as addr, keccak256, uint_word as word, unhex32, B32},
    header::TxHeader,
    outbox as ob, r19_bridge as tx,
    rules::Rules,
    schema::Value::{self, Bytes, Struct, Uint},
};

pub const ALICE: [u8; 20] = [0x11; 20];
pub const BOB: [u8; 20] = [0x22; 20];

// Test-only LIVE records. The bridge still checks both settings through make_line.
pub fn seed(s: &mut State, block: &Block, r: &mut Rules) -> Vec<B32> {
    assert_eq!(r.version, 19);
    r.eth_chain_id = 31337;
    r.outbox_value_register = 1;
    r.outbox_open_register = 2;
    for (i, role) in [
        (1, Role::CONSUMPTION_REGISTER),
        (2, Role::CONSUMPTION_REGISTER),
        (3, Role::W6529_GATEWAY),
        (4, Role::ASSET_ESCROW),
    ] {
        let account = [i as u8; 20];
        let line = EthLine {
            account,
            role,
            state: state::LIVE,
            ..Default::default()
        };
        typed::put(s, &keys::eth_line(i), &line).unwrap();
        typed::put(s, &keys::eth_line_of(&account), &EthLineOf { line: i }).unwrap();
    }
    let locked = BridgeLineKey {
        kind: b::kind::LOCKED,
        status: b::status::ACTIVE,
        decimals: 18,
        remote_token: [
            0x07, 0x96, 0x44, 0x7d, 0x77, 0x93, 0x82, 0xaf, 0xa9, 0x64, 0x58, 0x3e, 0x08, 0xe4,
            0x41, 0xd3, 0xc3, 0xa6, 0x1c, 0xaa,
        ],
        cap: 1000,
        min_amount: 1,
        ..Default::default()
    };
    r.bridge_line_keys[0] = locked;
    r.bridge_line_keys[1] = BridgeLineKey {
        kind: b::kind::ESCROWED,
        remote_token: [0; 20],
        symbol_length: 4,
        symbol: *b"wETH\0\0\0\0\0\0\0",
        ..locked
    };
    for i in 1..=2 {
        r.bridge_contracts_keys[i - 1] = BridgeContractsKey {
            c: [[(i + 2) as u8; 20], [0; 20], [0; 20]],
        };
        assert_eq!(
            bridge::make_line(s, r, i as u16, block.height).unwrap(),
            Some(0)
        );
    }
    money::credit_unbound(s, &ALICE, &r.currency_asset, 100, block.height).unwrap();

    set_head(s, 100);
    assert_eq!(
        bridge::escrow_event(s, &[4; 20], &deposit(1, 100, 100), block.height, true).unwrap(),
        "credited"
    );
    let asset = b::asset_of(&b::line_id(2));
    money::debit(s, Address, &addr(&ALICE), &asset, 40).unwrap();
    money::credit_unbound(s, &BOB, &asset, 40, block.height).unwrap();

    let p = Params::lone(r.clone());
    let lock_id = keccak256(b"test lock");
    let burn_id = keccak256(b"test burn");
    let signer = Signer::PreIdentity { address: ALICE };
    let mut cx = Cx {
        header: &TxHeader::default(),
        tx_id: &lock_id,
        signer: &signer,
        block,
        params: &p,
        tdh: &crate::tdh::HeldLists::new(),
        rosters: &crate::consensus::NoRosters,
        meter: &crate::meter::Meter::unlimited(),
        fee: None,
        entry_ordinal: &crate::EntryOrdinal::new(),
        cosigners: &[],
        signer_key: None,
        signed: &[],
    };
    let lock = BridgeLock {
        line_id: b::line_id(1),
        amount: 100,
        recipient: addr(&ALICE),
    };
    check_lock(&lock).unwrap();
    bridge::lock(s, &cx, &lock).unwrap();
    let burn = BridgeBurn {
        line_id: b::line_id(2),
        amount: 15,
        recipient: addr(&BOB),
    };
    check_burn(&burn).unwrap();
    let bob = Signer::PreIdentity { address: BOB };
    cx.signer = &bob;
    cx.tx_id = &burn_id;
    bridge::burn(s, &cx, &burn).unwrap();

    // The proposal executor normally supplies the approved bodies and proposal IDs.
    let call = Struct(vec![
        Bytes(vec![0x19; 20]),
        Bytes(vec![0x19; 20]),
        Bytes(vec![0x29; 20]),
        Value::b32(&counter_hash()),
        Uint(0),
        Uint(0),
        Uint(100_000),
        Value::b32(&keccak256(&CALLDATA)),
        Bytes(CALLDATA.to_vec()),
        Uint(0),
        Uint(604_800),
        Uint(86_400),
        Uint(0),
    ]);
    run_network(s, &cx, tx::CALL, &call, &keccak256(b"test proposal")).unwrap();
    let cancel = Struct(vec![Uint(2), Value::b32(&entry(s, 2).entry_id)]);
    run_network(s, &cx, tx::VOID, &cancel, &keccak256(b"test cancellation")).unwrap();
    let ids: Vec<_> = (0..4).map(|i| entry(s, i).entry_id).collect();
    let mut acc = ob::acc();
    outbox::catch_up(s, &mut acc).unwrap();
    assert_eq!(ob::root_of(&acc), ob::outbox_root(&ids));
    ids
}

pub const CALLDATA: [u8; 4] = [0xd0, 0x9d, 0xe0, 0x8a];

pub fn counter_hash() -> B32 {
    unhex32("0xc56073f1861dd07bc2a7d9ac0f962cfbe7ce62e245c0bab22fa8d0e54c5d27eb").unwrap()
}

pub fn log(
    kind: EventKind,
    line: u16,
    block_number: u64,
    index: Option<u128>,
    words: &[B32],
) -> EthEvent {
    let mut topics = vec![kind.topic0()];
    topics.extend(index.map(word));
    let data = words.concat();
    EthEvent {
        line,
        block_number,
        log_index: 0,
        topics,
        data_length: data.len() as u32,
        data,
    }
}

pub fn deposit(seq: u128, amount: u128, block: u64) -> EthEvent {
    let alice = addr(&ALICE);
    log(
        EventKind::Deposited,
        4,
        block,
        Some(seq),
        &[
            word(amount),
            word(2),
            alice,
            word(u128::from(block) + 50_400),
            alice,
        ],
    )
}

pub fn set_head(s: &mut State, number: u64) {
    let mut input = EthInput::default();
    input.head.number = number;
    typed::put(s, &keys::eth_input(), &input).unwrap();
}

pub fn entry(s: &State, i: u64) -> OutboxEntry {
    typed::get(s, &keys::outbox_entry(i)).unwrap()
}
