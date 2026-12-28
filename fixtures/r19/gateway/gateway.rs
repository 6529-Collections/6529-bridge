//! Offline chain-exec integration test on bd0c606. See README.md.
#[path = "common/bridge_world.rs"]
pub mod world;

use chain_exec::{bridge, money, typed};
use chain_state::{
    commitment::StateCommitment,
    keys::{self, HolderKind},
    proof::StateProof,
    state::{StateScan, StateWrite},
    State,
};
use chain_tx::{
    bridge::{kind, line_id, status, BridgeContractsKey, BridgeLineKey},
    eth_lines::{state::LIVE, EthLineRole, EventKind, Log},
    hash::{address_word, hex},
    outbox,
    rules::Rules,
};
use serde_json::json;
use world::{addr, copy_of, topic, u256, w32, word, World, ALICE};

const REGISTER: [u8; 20] = [1; 20];
const GATE: [u8; 20] = [3; 20];
const RECEIVER: [u8; 20] = [0x11; 20];
const BURNER: [u8; 20] = [0x22; 20];
const RELAYER: [u8; 20] = [0x33; 20];

fn token() -> [u8; 20] {
    // RLP([gateway, 1]) for the first CREATE.
    let input = [&[0xd6, 0x94][..], &GATE, &[1]].concat();
    chain_tx::hash::keccak256(&input)[12..].try_into().unwrap()
}

pub fn start() -> World {
    let mut w = World::new();
    w.now = 1_800_000_000_000;
    w.r = Rules::rule19_devnet([7; 32]);
    w.r.eth_chain_id = 31337;
    w.r.outbox_value_register = 1;
    w.r.eth_grid_blocks = 1;
    w.r.eth_attest_window = 1;
    w.s = State::new();
    let input = typed::EthInput {
        head: world::head_of(99, 1_799_999_988),
        ..Default::default()
    };
    typed::put(&mut w.s, &keys::eth_input(), &input).unwrap();
    world::lines::open(&mut w.s, &w.r).unwrap();
    assert_eq!(w.r.version, 19);
    // Synthetic listings. The test does not prove a deployment or attest an Ethereum head.
    for (i, account, role, share) in [
        (1, REGISTER, EthLineRole::CONSUMPTION_REGISTER, 12),
        (3, GATE, EthLineRole::W6529_GATEWAY, 4),
    ] {
        w.put_line(
            i,
            &typed::EthLine {
                account,
                role,
                rank: 1,
                share,
                state: LIVE,
                from_block: 100,
                code_hash: [1; 32],
                ..Default::default()
            },
        );
    }
    w.r.bridge_line_keys[0] = BridgeLineKey {
        kind: kind::LOCKED,
        status: status::ACTIVE,
        decimals: 18,
        remote_token: token(),
        cap: 1000,
        min_amount: 1,
        ..Default::default()
    };
    w.r.bridge_contracts_keys[0] = BridgeContractsKey {
        c: [GATE, [0; 20], [0; 20]],
    };
    assert_eq!(bridge::make_line(&mut w.s, &w.r, 1, 99).unwrap(), Some(0));
    let asset = w.r.currency_asset;
    typed::put(
        &mut w.s,
        &keys::asset(&asset),
        &typed::Asset {
            decimals: 18,
            issued: 1000,
            cap: 1000,
            symbol: "Test".into(),
            ..Default::default()
        },
    )
    .unwrap();
    money::credit(
        &mut w.s,
        HolderKind::Address,
        &address_word(&addr(ALICE)),
        &asset,
        1000,
    )
    .unwrap();
    w
}

fn balances(w: &World, locker: u128, locked: u128, burner: u128, burned: u128) {
    let l = w.bline(1);
    let account = |a| w.balance(HolderKind::Address, &address_word(&a), &l.asset_id);
    let asset = typed::get::<typed::Asset, _>(&w.s, &keys::asset(&l.asset_id)).unwrap();
    assert_eq!(account(addr(ALICE)), locker);
    assert_eq!(account(RECEIVER), 0);
    assert_eq!(account(BURNER), burner);
    assert_eq!(asset.burned, burned);
    assert_eq!(asset.issued, locker + locked + burner + burned);
    assert_eq!(bridge::lock_of(&w.s, &line_id(1), &l).unwrap(), locked);
    assert_eq!(l.out - l.refunded - l.in_ - l.destroyed, locked);
    assert_eq!((l.short, l.lost, l.faults), (0, 0, 0));
    assert!(bridge::equations(&w.s).unwrap().is_empty());
}

fn restart(w: &mut World) {
    let mut fresh = State::new();
    for (key, value) in w.s.range(&[], None, usize::MAX).unwrap() {
        fresh.set(&key, value).unwrap();
    }
    assert_eq!(w.s.roots(), fresh.roots());
    w.s = fresh;
}

pub fn lock(w: &mut World, amount: u128) -> Result<(u64, u64), world::Refusal> {
    w.transfer_body(
        false,
        ALICE,
        line_id(1),
        amount,
        address_word(&RECEIVER),
        b"test lock",
    )
}

fn proof(w: &World, key: Vec<u8>, height: u64) -> StateProof {
    let (app_state_root, registration_root) = w.s.roots();
    let p = StateProof {
        header_version: 1,
        header_fields_hash: [0x19; 32],
        fields: StateCommitment {
            network_id: w.r.network_id,
            rule_version: w.r.version,
            height,
            native_time: w.now,
            app_state_root,
            registration_root,
            outbox_root: outbox::root_of(&w.outbox),
            eth_input_root: w.input_root(),
            ..Default::default()
        },
        proof: w.s.prove(&key).unwrap(),
    };
    p.verify(&p.block_root()).unwrap();
    p
}

#[test]
fn gateway() {
    let mut w = start();
    balances(&w, 1000, 0, 0, 0);
    let line = line_id(1);
    let admission = proof(&w, keys::bridge_line(&line), 99);
    let opening = |key| hex(&proof(&w, key, 99).encode());
    let mut fixture = json!({
        "token": hex(&token()), "network": hex(&w.r.network_id), "line": hex(&line),
        "admission": hex(&admission.block_root()), "emptyRoot": hex(&admission.fields.outbox_root),
        "contractProof": opening(keys::bridge_contract(&address_word(&GATE))),
        "admissionProof": hex(&admission.encode()),
        "ethLineProof": opening(keys::eth_line(3)), "registerProof": opening(keys::eth_line(1)),
    });
    let limit = |value, log_index, n| Log {
        account: GATE,
        block_number: w.top(),
        log_index,
        topics: vec![topic(EventKind::LimitSet), word(n)],
        data: u256(value),
    };
    assert_eq!(w.top(), 100);
    let reports = [limit(1000, 1, 3), limit(1, 2, 5)];
    assert_eq!(w.deliver_logs(&reports), vec![(3, "cap"), (3, "minimum")]);
    assert_eq!(bridge::min_now(&w.bline(1), &w.r), 1);
    assert!(lock(&mut w, 0).is_err());
    assert!(lock(&mut w, 1001).is_err());
    let mut exact = copy_of(&w);
    lock(&mut exact, 1000).unwrap();
    balances(&exact, 0, 1000, 0, 0);
    assert!(lock(&mut exact, 1).is_err());
    // A separate full-cap mint followed by a one-unit return and relock.
    // A bucket with 1,000 units/day regains that unit after 86.4 seconds.
    let limit_mint = typed::get::<typed::OutboxEntry, _>(&exact.s, &keys::outbox_entry(0)).unwrap();
    let full = proof(&exact, keys::bridge_line(&line), 100);
    let owner = addr(ALICE);
    let release = Log {
        account: GATE,
        block_number: exact.top(),
        log_index: 1,
        topics: vec![topic(EventKind::Burned), word(1)],
        data: [u256(2), u256(1), u256(2), w32(&owner), w32(&owner)].concat(),
    };
    assert_eq!(exact.deliver_logs(&[release]), vec![(3, "returned")]);
    balances(&exact, 1, 999, 0, 0);
    exact.now += 24_000;
    exact
        .transfer_body(false, ALICE, line, 1, address_word(&RECEIVER), b"relock")
        .unwrap();
    balances(&exact, 0, 1000, 0, 0);
    let second = typed::get::<typed::OutboxEntry, _>(&exact.s, &keys::outbox_entry(1)).unwrap();
    let refill = proof(&exact, keys::bridge_line(&line), 101);
    fixture["full"] = json!({
        "blockRoot":hex(&full.block_root()), "outboxRoot":hex(&full.fields.outbox_root),
        "proof":hex(&full.encode()), "dataHash":hex(&limit_mint.data_hash), "id":hex(&limit_mint.entry_id)
    });
    fixture["refill"] = json!({
        "blockRoot":hex(&refill.block_root()), "outboxRoot":hex(&refill.fields.outbox_root),
        "proof":hex(&refill.encode()), "dataHash":hex(&second.data_hash), "origin":hex(&second.origin)
    });
    assert_eq!(lock(&mut w, 100), Ok((1, 0)));
    restart(&mut w);
    balances(&w, 900, 100, 0, 0);
    let mint = typed::get::<typed::OutboxEntry, _>(&w.s, &keys::outbox_entry(0)).unwrap();
    let backing = proof(&w, keys::bridge_line(&line), 100);
    // Negative fixture only. Keep the authentic MINT leaf, but supply an
    // inconsistent ledger that would back only 99 units of this 100.
    let mut invalid = copy_of(&w);
    let mut inconsistent = invalid.bline(1);
    inconsistent.refunded = 1;
    invalid.put_bline(1, &inconsistent);
    let insufficient = proof(&invalid, keys::bridge_line(&line), 100);
    fixture["invalid"] = json!({
        "blockRoot":hex(&insufficient.block_root()), "proof":hex(&insufficient.encode())
    });
    let consumed = [w32(&GATE), u256(0), mint.entry_id.to_vec(), w32(&RELAYER)].concat();
    let consume = Log {
        account: REGISTER,
        block_number: w.top(),
        log_index: 0,
        topics: vec![topic(EventKind::Consumed)],
        data: consumed.clone(),
    };
    // Expiry on another branch needs delivered register coverage, even after waiting.
    let mut expired = copy_of(&w);
    expired.now = (mint.expires_at + 1) * 1000;
    assert!(expired.refund(1).is_err());
    balances(&expired, 900, 100, 0, 0);
    expired.commit_until(mint.expires_at);
    expired.refund(1).unwrap();
    assert!(expired.refund(1).is_err());
    balances(&expired, 1000, 0, 0, 0);
    assert_eq!(expired.bline(1).refunded, 100);
    // The register's event arrives after local expiry. No local timer paid the locker.
    w.now = (mint.expires_at + 1) * 1000;
    assert_eq!(w.deliver_logs(&[consume]), vec![(1, "executed")]);
    assert!(w.refund(1).is_err());
    assert_eq!(w.bline(1).executed, 100);
    balances(&w, 900, 100, 0, 0);
    let burn = |class, recipient_kind, recipient| {
        [
            u256(class),
            u256(15),
            u256(recipient_kind),
            recipient,
            w32(&BURNER),
        ]
        .concat()
    };
    let returned = burn(2, 2, w32(&BURNER));
    let destroyed = burn(3, 0, u256(0));
    let event = |data| Log {
        account: GATE,
        block_number: w.top(),
        log_index: 1,
        topics: vec![topic(EventKind::Burned), word(1)],
        data,
    };
    let mut destroy = copy_of(&w);
    assert_eq!(
        destroy.deliver_logs(&[event(destroyed.clone())]),
        vec![(3, "destroyed")]
    );
    balances(&destroy, 900, 85, 0, 15);
    let evs = w.commit(&[event(returned.clone())], None, None).unwrap();
    restart(&mut w);
    balances(&w, 900, 100, 0, 0);
    let items = w.deliver_all(&evs, 2048);
    balances(&w, 900, 85, 15, 0);
    restart(&mut w);
    assert!(w.apply(&items[0]).is_err());
    balances(&w, 900, 85, 15, 0);
    assert_eq!(w.bline(1).seen0(), 1);
    fixture["mint"] = json!({
        "blockRoot":hex(&backing.block_root()), "outboxRoot":hex(&backing.fields.outbox_root),
        "proof":hex(&backing.encode()), "notBefore":mint.not_before, "expiresAt":mint.expires_at,
        "origin":hex(&mint.origin), "policy":hex(&mint.policy_hash), "dataHash":hex(&mint.data_hash),
        "id":hex(&mint.entry_id)
    });
    fixture["logs"] = json!({
        "consumed":hex(&consumed), "consumedTopic":hex(&topic(EventKind::Consumed)),
        "burnedTopic":hex(&topic(EventKind::Burned)), "return":hex(&returned), "destroy":hex(&destroyed),
        "limitTopic":hex(&topic(EventKind::LimitSet))
    });
    let data = serde_json::to_string_pretty(&fixture).unwrap() + "\n";
    let path = "tests/gateway.json";
    if std::env::var_os("WRITE_GATEWAY_FIXTURE").is_some() {
        std::fs::write(path, &data).unwrap();
    }
    assert_eq!(
        serde_json::from_str::<serde_json::Value>(&std::fs::read_to_string(path).unwrap()).unwrap(),
        fixture
    );
}
