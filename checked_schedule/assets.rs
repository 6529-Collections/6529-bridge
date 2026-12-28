//! Checked devnet history: listed accounts, signed transactions and asset proofs.
use super::*;
use chain_tx::{
    block::SignedBlockHeader,
    hash::{address_word, tag, uint_word, unhex, unhex32},
};
#[path = "asset_escrow.rs"]
mod escrow;
fn runtime(n: u8) -> B32 {
    unhex32(match n {
        1 => "0x1886921389f8be339159066843936b0eaa70f76f0cc205f5af395e8ae36688c4",
        3 => "0x3b30edd8a8fdc16eace817e1b8f9ffe0c80b5316cf1349405ad2386107d7d94d",
        4 => "0x1945a8abb827faf1e6b370543f61fff07d0797d7516e54878a4e7f581bd9abe5",
        _ => unreachable!(),
    })
    .unwrap()
}
fn listed_schedule() -> Schedule {
    use chain_tx::{
        bridge::{BridgeContractsKey, BridgeLineKey},
        params as p,
    };
    let mut rows = schedule(24 * DAY_MS, 30 * DAY_MS).entries().to_vec();
    let change = |e: &mut Entry, key, value| {
        e.params.iter_mut().find(|a| a.0 == key).unwrap().1 = value;
        *e = Entry::new(
            e.rule_version,
            e.params.clone(),
            e.activation_slot,
            e.activation_time_ms,
        );
    };
    change(
        &mut rows[12],
        p::ETH_CHAIN_ID,
        31337u64.to_be_bytes().to_vec(),
    );
    for (i, role) in [(1, 6), (3, 5), (4, 4)] {
        let line = chain_tx::eth_lines::EthLineParam {
            account: [i as u8; 20],
            code_hash: runtime(i as u8),
            role,
            rank: 1,
            share: 4,
            last_block: 0,
        };
        change(&mut rows[17], p::ETH_LINE_BASE + i, line.encode().to_vec());
    }
    change(
        &mut rows[17],
        p::OUTBOX_VALUE_REGISTER,
        1u16.to_be_bytes().to_vec(),
    );
    let token = keccak256(&[&[0xd6, 0x94][..], &[3; 20], &[1]].concat())[12..]
        .try_into()
        .unwrap();
    let key = BridgeLineKey {
        kind: 1,
        status: 1,
        decimals: 18,
        cap: 1000,
        min_amount: 1,
        remote_token: token,
        ..Default::default()
    };
    let contracts = BridgeContractsKey {
        c: [[3; 20], [0; 20], [0; 20]],
    };
    let eth = BridgeLineKey {
        kind: 2,
        remote_token: [0; 20],
        symbol_length: 4,
        symbol: *b"wETH\0\0\0\0\0\0\0",
        ..key
    };
    let vault = BridgeContractsKey {
        c: [[4; 20], [0; 20], [0; 20]],
    };
    let settings = vec![
        (p::BRIDGE_LINE_BASE + 1, key.encode().to_vec()),
        (p::BRIDGE_LINE_BASE + 2, eth.encode().to_vec()),
        (p::BRIDGE_CONTRACTS_BASE + 1, contracts.encode().to_vec()),
        (p::BRIDGE_CONTRACTS_BASE + 2, vault.encode().to_vec()),
    ];
    // The line can only be created after both listed roles are proven LIVE.
    // A second entry changes parameters while keeping the same rule version.
    rows.push(Entry::new(19, settings, 456, T0 + 19 * DAY_MS));
    let sched = Schedule::rule19_devnet(
        decode_schedule_file(&encode_schedule_file(&rows).unwrap()).unwrap(),
        NID,
    );
    assert_eq!(sched.check(), Vec::<String>::new());
    sched
}

// One synthetic Ethereum state. The three account paths differ in their
// first nibble. A 17-item branch points to three 63-nibble leaves. Each
// account has nonce one, zero ETH, empty storage and the fixed runtime.
fn account_trie() -> (Vec<u8>, Vec<(u8, Vec<u8>)>) {
    let mut leaves = vec![];
    let mut branch = vec![0xf8, 113];
    let mut occupied = vec![None; 16];
    for n in [1, 3, 4] {
        let path = keccak256(&[n; 20]);
        let mut leaf = vec![0xf8, 105, 0xa0, 0x30 | (path[0] & 0x0f)];
        leaf.extend(&path[1..]);
        leaf.extend([0xb8, 70, 0xf8, 68, 1, 0x80, 0xa0]);
        leaf.extend(chain_tx::eth_proof::empty_trie());
        leaf.push(0xa0);
        leaf.extend(runtime(n));
        assert!(occupied[(path[0] >> 4) as usize]
            .replace(keccak256(&leaf))
            .is_none());
        leaves.push((n, leaf));
    }
    for child in occupied {
        if let Some(hash) = child {
            branch.push(0xa0);
            branch.extend(hash)
        } else {
            branch.push(0x80)
        }
    }
    branch.push(0x80);
    (branch, leaves)
}
fn lock_inputs(c: &Chain, signers: &Signers, slot: u64, body: &mut propose::Contents) {
    if slot == 436 {
        escrow::push_head(
            c,
            signers,
            slot,
            body,
            32,
            keccak256(&account_trie().0),
            chain_tx::eth_input::no_events(),
        );
    }
    if slot == 437 {
        let (root, leaves) = account_trie();
        for (n, leaf) in leaves {
            let op = Op::ExternalInputSubmit(chain_tx::eth_ops::ExternalInputSubmit {
                trie: 1,
                number: 32,
                account: [n; 20],
                nodes: vec![root.clone(), leaf],
                line: n.into(),
                ..Default::default()
            });
            body.txs.push(tx(
                match n {
                    1 => 2,
                    3 => 3,
                    _ => 5,
                },
                ZERO32,
                op,
                slot,
                0,
            ));
        }
    }
    if slot == 458 {
        let line_id = chain_tx::bridge::line_id(1);
        let l = chain_exec::bridge::line(&c.state, &line_id)
            .unwrap()
            .unwrap();
        assert_eq!(l.cap, 1000);
        let op = Op::BridgeLock(chain_tx::bridge_ops::BridgeLock {
            line_id,
            amount: 100,
            recipient: chain_tx::hash::address_word(&[0x11; 20]),
        });
        body.txs.push(tx(4, ZERO32, op, slot, 0));
    }
    escrow::escrow_inputs(c, signers, slot, body);
}

fn lock_check(c: &Chain, signers: &Signers, slot: u64, b: &mut Value) {
    if let Some(system) = b["system"].as_array() {
        assert_eq!(system.len(), 1);
        let item = unhex(system[0].as_str().unwrap()).unwrap();
        if item.starts_with(&[0, 4]) {
            b["systemUncompressed"] = json!(hex(&Signature::from_bytes(&item[item.len() - 96..])
                .unwrap()
                .serialize()));
        }
    }
    if b.get("system").is_none() {
        b["system"] = json!([]);
    }
    escrow::escrow_check(c, signers, slot, b);
    if slot == 437 {
        assert!(chain_exec::eth::lines::register_live(&c.state, 1).unwrap());
        for i in [1, 3, 4] {
            let l = chain_exec::eth::lines::line(&c.state, i).unwrap().unwrap();
            assert_eq!(l.state, chain_tx::eth_lines::state::LIVE);
        }
    }
    if !matches!(slot, 456 | 458 | 472 | 482) {
        return;
    }
    let fields = c
        .beside
        .finalized_commitment(&c.state, &c.sched, c.slot, c.height)
        .unwrap();
    let header = SignedBlockHeader::decode(&unhex(b["header"].as_str().unwrap()).unwrap()).unwrap();
    assert_eq!(header.block_root(), c.root);
    // A zero balance drops out of the native state. Prove absence only
    // for the cleared withdrawal hold, and membership for all other keys.
    let escrow_id = chain_tx::bridge::line_id(2);
    let cleared_hold = state_keys::balance(
        state_keys::HolderKind::BridgeLock,
        &escrow_id,
        &chain_tx::bridge::asset_of(&escrow_id),
    );
    let proof = |key: Vec<u8>| {
        let p = StateProof {
            header_version: 1,
            header_fields_hash: header.fields_hash(),
            fields: fields.clone(),
            proof: c.state.prove(&key).unwrap(),
        };
        let bytes = p.encode();
        StateProof::decode(&bytes).unwrap().verify(&c.root).unwrap();

        assert_eq!(
            p.proof.value.is_none(),
            slot == 482 && key == cleared_hold,
            "slot {slot} key {}",
            hex(&key)
        );
        hex(&bytes)
    };
    for (name, n, i, lock) in [
        ("gateway", 3, 1, "lockProof"),
        ("escrow", 4, 2, "holdProof"),
    ] {
        let lid = chain_tx::bridge::line_id(i);
        let l = chain_exec::bridge::line(&c.state, &lid).unwrap().unwrap();
        b["proofs"][name] = json!({
            "lineId":hex(&lid),"lineNumber":n,
            "contractProof":proof(state_keys::bridge_contract(&address_word(&[n;20]))),
            "lineProof":proof(state_keys::bridge_line(&lid)),
            "ethLineProof":proof(state_keys::eth_line(n.into())),
            "registerProof":proof(state_keys::eth_line(1)),
        });
        let amount = chain_exec::bridge::lock_of(&c.state, &lid, &l).unwrap();
        if amount > 0 || slot == 482 {
            b["proofs"][lock] = json!(proof(state_keys::balance(
                state_keys::HolderKind::BridgeLock,
                &lid,
                &l.asset_id
            )));
        }
        let expected = match (i, slot) {
            (1, 458) => 100,
            (1, 472 | 482) => 85,
            (2, 472) => 15,
            _ => 0,
        };
        assert_eq!(amount, expected);
        if i == 2 && slot == 482 {
            let balance = |w| {
                proof(state_keys::balance(
                    state_keys::HolderKind::Address,
                    &address_word(&validator(w).address()),
                    &l.asset_id,
                ))
            };
            b["proofs"]["escrowDepositor"] = json!(balance(3));
            b["proofs"]["escrowRecipient"] = json!(balance(4));
            b["proofs"]["escrowAsset"] = json!(proof(state_keys::asset(&l.asset_id)));
        }
        if i == 1 && matches!(slot, 472 | 482) {
            assert_eq!((l.executed, l.in_, l.short, l.faults), (100, 15, 0, 0));
            let returned = chain_exec::money::balance(
                &c.state,
                state_keys::HolderKind::Address,
                &address_word(&[0x22; 20]),
                &l.asset_id,
            )
            .unwrap();
            assert_eq!(returned, 15);
            b["proofs"]["burnerBalance"] = json!(proof(state_keys::balance(
                state_keys::HolderKind::Address,
                &address_word(&[0x22; 20]),
                &l.asset_id
            )));
        }
    }
    if slot == 458 {
        let e =
            typed::get::<typed::OutboxEntry, _>(&c.state, &state_keys::outbox_entry(0)).unwrap();
        assert_eq!(e.kind, 3);
        assert_eq!(hex(&e.origin), b["txs"][0]["id"]);
        b["entry"] = entry(c, 0);
        b["proofs"]["outboxEntry"] = json!(proof(state_keys::outbox_entry(0)));
    }
    if slot == 472 {
        b["entry"] = entry(c, 1);
        b["proofs"]["outboxEntry"] = json!(proof(state_keys::outbox_entry(1)));
    }
}
fn entry(c: &Chain, i: u64) -> Value {
    let e = typed::get::<typed::OutboxEntry, _>(&c.state, &state_keys::outbox_entry(i)).unwrap();
    let (kind, amount, to) = if i == 0 {
        (chain_tx::bridge::MINT_TAG, 100, [0x11; 20])
    } else {
        (chain_tx::bridge::WITHDRAW_TAG, 15, validator(4).address())
    };
    let payload = [
        tag(kind),
        e.issuer,
        uint_word((i + 1).into()),
        address_word(&to),
        uint_word(amount),
    ]
    .concat();
    assert_eq!(keccak256(&payload), e.data_hash);
    let count = i + 1;
    assert_eq!(e.kind, i as u16 + 3);
    assert_eq!(e.register_line, 1);
    json!({
       "index":i,"issuerKind":e.issuer_kind,"issuer":hex(&e.issuer),"policyHash":hex(&e.policy_hash),"line":hex(&e.line),"seq":e.seq,"kind":e.kind,
       "dataHash":hex(&e.data_hash),"notBefore":e.not_before,"noticeSec":e.notice_sec,"expiresAt":e.expires_at,"origin":hex(&e.origin),
       "register":hex(&[1;20]),"registerLine":e.register_line,"payload":hex(&payload),"entryId":hex(&e.entry_id),
       "root":hex(&chain_tx::outbox::root_of(&c.beside.outbox)),"count":count,"siblings":[]
    })
}

#[test]
fn checked_assets() {
    let mut h = history_until("assets", listed_schedule(), lock_inputs, lock_check, 490);
    assert_eq!(
        h["rules"]["scheduleRoot"],
        "0xd44a9424449e5e951054c7f1ae16214e7509f29161f06cfc29e80e2d57e4c42b"
    );
    let blocks = h["blocks"].as_array_mut().unwrap();
    for (source, accepted) in [(456, 464), (458, 466), (472, 480), (482, 490)] {
        let root = &blocks[source - 432]["root"];
        assert_ne!(&blocks[accepted - 432 - 1]["finalizedRoot"], root);
        assert_eq!(&blocks[accepted - 432]["finalizedRoot"], root);
    }
    for (slot, n) in [(437, 3), (458, 1), (467, 1), (468, 1)] {
        let txs = blocks[slot - 432]["txs"].as_array().unwrap();
        assert_eq!(txs.len(), n);
        assert!(txs
            .iter()
            .all(|tx| tx["code"] == 0 && tx["feePaid"].as_u64().unwrap() > 0));
    }
    let mint = blocks[458 - 432]
        .as_object_mut()
        .unwrap()
        .remove("entry")
        .unwrap();
    let mut withdraw = blocks[472 - 432]
        .as_object_mut()
        .unwrap()
        .remove("entry")
        .unwrap();
    // Consumption prunes the pending entry at 468. The cumulative list
    // retains its leaf, which we saved from the signed block at 458.
    let ids = [&mint, &withdraw].map(|e| unhex32(e["entryId"].as_str().unwrap()).unwrap());
    assert_eq!(hex(&chain_tx::outbox::outbox_root(&ids[..1])), mint["root"]);
    assert_eq!(hex(&chain_tx::outbox::outbox_root(&ids)), withdraw["root"]);
    assert_eq!(withdraw["origin"], blocks[468 - 432]["txs"][0]["id"]);
    let mut later = mint.clone();
    later["count"] = json!(2);
    later["root"] = withdraw["root"].clone();
    later["siblings"] = json!([withdraw["entryId"]]);
    withdraw["siblings"] = json!([mint["entryId"]]);
    h["mint"] = mint;
    h["outboxIds"] = json!([later["entryId"], withdraw["entryId"]]);
    h["entries"] = json!([later, withdraw]);
    let path = std::env::var_os("CHECKED_ASSETS_OUTPUT").unwrap();
    std::fs::write(
        path,
        format!("{}\n", serde_json::to_string_pretty(&h).unwrap()),
    )
    .unwrap();
}
