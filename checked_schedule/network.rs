//! Separate checked profile. The exporter owns block construction and validation.
//! These hooks add only signed inputs and read validated results.
use super::*;
use chain_tx::{
    block::SignedBlockHeader,
    eth_input::{no_events, EthHead},
    eth_lines::{self, EthEvent, EthEvents, EthLineParam, EthLineRole, EventKind},
    hash::{address_word, tag, uint_word, unhex, unhex32},
    params,
};

const OPEN: [u8; 20] = [2; 20];
const LINE: [u8; 20] = [0x19; 20];
const COUNTER: [u8; 20] = [0x29; 20];
const REGISTER_CODE: &str = "0x8a949d0f2d6c20a81ca41cd59bb0f424f6c48a85c15ab2d2e9880eb1311ce5b9";
const COUNTER_CODE: &str = "0xc56073f1861dd07bc2a7d9ac0f962cfbe7ce62e245c0bab22fa8d0e54c5d27eb";

fn network_schedule() -> Schedule {
    let mut rows = schedule(24 * DAY_MS, 30 * DAY_MS).entries().to_vec();
    let line = EthLineParam {
        account: OPEN,
        code_hash: unhex32(REGISTER_CODE).unwrap(),
        role: EthLineRole::CONSUMPTION_REGISTER,
        rank: 1,
        share: 1,
        last_block: 0,
    };
    for (version, key, value) in [
        (13, params::ETH_CHAIN_ID, 31337u64.to_be_bytes().to_vec()),
        (18, params::ETH_LINE_BASE + 2, line.encode().to_vec()),
        (18, params::OUTBOX_OPEN_REGISTER, 2u16.to_be_bytes().to_vec()),
    ] {
        let row = &mut rows[version - 1];
        row.params.iter_mut().find(|p| p.0 == key).unwrap().1 = value;
        *row = Entry::new(
            row.rule_version,
            row.params.clone(),
            row.activation_slot,
            row.activation_time_ms,
        );
    }
    let file = encode_schedule_file(&rows).unwrap();
    let sched = Schedule::rule19_devnet(decode_schedule_file(&file).unwrap(), NID);
    assert_eq!(sched.check(), Vec::<String>::new());
    let r = sched.rules_at(432).unwrap();
    assert_eq!((r.eth_chain_id, r.outbox_open_register), (31337, 2));
    assert!(chain_tx::network::listed(r, (0x0d03, 1)));
    sched
}

// One-account synthetic Ethereum state trie. The RLP leaf holds the full
// address path, nonce one, zero balance, empty storage and the register hash.
fn account_leaf() -> Vec<u8> {
    let path = keccak256(&OPEN);
    let mut n = vec![0xf8, 106, 0xa1, 0x20];
    n.extend(path);
    n.extend([0xb8, 70, 0xf8, 68, 1, 0x80, 0xa0]);
    n.extend(chain_tx::eth_proof::empty_trie());
    n.push(0xa0);
    n.extend(unhex32(REGISTER_CODE).unwrap());
    n
}

fn create_tx(c: &Chain) -> Vec<u8> {
    use chain_tx::{
        network::{NetworkAction, NetworkCreate},
        ops::Op,
        schema::Value::{self, Bytes, Struct, Uint},
    };
    let calldata = keccak256(b"increment()")[..4].to_vec();
    let counter = unhex32(COUNTER_CODE).unwrap();
    let body = Struct(vec![
        Bytes(LINE.to_vec()),
        Bytes(LINE.to_vec()),
        Bytes(COUNTER.to_vec()),
        Value::b32(&counter),
        Uint(0),
        Uint(0),
        Uint(100_000),
        Value::b32(&keccak256(&calldata)),
        Bytes(calldata),
        Uint(0),
        Uint(604_800),
        Uint(86_400),
        Uint(0),
    ]);
    let i = c
        .list(N0 + 18)
        .iter()
        .position(|e| e.account == validator(2).key_id())
        .unwrap();
    let o = Op::NetworkCreate(NetworkCreate {
        account: chain_tx::network::account(),
        expires_at: T0 + 440 * 3_600_000 + 604_860_000,
        action: NetworkAction {
            pair: (0x0d03, 1),
            body,
        },
        creator_indices: vec![i as u32],
    });
    tx(2, ZERO32, o, 440, 1)
}

fn proposal(c: &Chain) -> B32 {
    let t = chain_tx::envelope::SignedTx::decode_admitted(&create_tx(c), c.sched.rules_at(440).unwrap()).unwrap();
    chain_tx::ids::proposal_id(&t.tx_id().unwrap())
}

fn state_proposal(c: &Chain) -> typed::Proposal2 {
    let typed::StoredProposal::V2(p) = chain_exec::handlers::proposal_actions::read(&c.state, &proposal(c))
        .unwrap()
        .unwrap()
    else {
        panic!("expected ProposalValue2")
    };
    p
}

fn network_vote(c: &Chain) -> Vec<u8> {
    use chain_tx::{
        network::{ApprovalEntry, ProposalApprove2},
        ops::Op,
    };
    let id = proposal(c);
    let digest = chain_exec::handlers::network::approvals::direct_digest(&NID, &id, &state_proposal(c));
    let mut entries = vec![];
    for (i, e) in c.list(N0 + 18).iter().enumerate() {
        let approver = (0..6).map(validator).find(|w| w.key_id() == e.account).unwrap();
        entries.push(ApprovalEntry {
            form: 1,
            account: e.account,
            indices: vec![i as u32],
            proof: approver.sign(&digest).to_vec(),
            co_proofs: vec![],
        });
    }
    entries.sort_by_key(|e| e.account);
    tx(
        2,
        ZERO32,
        Op::ProposalApprove2(ProposalApprove2 {
            proposal_id: id,
            entries,
        }),
        441,
        2,
    )
}

fn attest(c: &Chain, signers: &Signers, slot: u64, head: EthHead, events_root: B32) -> Vec<u8> {
    let round = c.sched.cycle_day(slot).unwrap() as u32;
    let mut item = chain_exec::eth::head::EthHeadAttest {
        head,
        events_root,
        round,
        source_class: 1,
        signers: vec![63],
        aggregate: [0; 96],
    };
    let sigs = c
        .list(round)
        .iter()
        .map(|e| {
            signers[&e.key_id]
                .sign_eth_head(31337, round, &item.attest_root(), 1)
                .unwrap()
        })
        .collect::<Vec<_>>();
    item.aggregate = aggregate(&sigs.iter().collect::<Vec<_>>()).unwrap().to_bytes();
    item.system_item()
}

fn before(c: &Chain, signers: &Signers, slot: u64, body: &mut propose::Contents) {
    if slot == 436 {
        let head = EthHead {
            number: 32,
            hash: keccak256(b"test eth head"),
            state_root: keccak256(&account_leaf()),
            receipts_root: chain_tx::eth_proof::empty_trie(),
            timestamp: T0 / 1000 + 435 * 3600,
        };
        body.system.push(attest(c, signers, slot, head, no_events()));
    }
    if slot == 437 {
        let op = Op::ExternalInputSubmit(chain_tx::eth_ops::ExternalInputSubmit {
            trie: 1,
            number: 32,
            account: OPEN,
            nodes: vec![account_leaf()],
            line: 2,
            ..Default::default()
        });
        body.txs.push(tx(2, ZERO32, op, slot, 0));
    }
    if slot == 440 {
        assert!(chain_exec::eth::lines::register_live(&c.state, 2).unwrap());
        body.txs.push(create_tx(c));
    }
    if slot == 441 {
        body.txs.push(network_vote(c));
    }
    if slot == 442 {
        let p = state_proposal(c);
        assert_eq!((p.sums[0].sum, p.approvals), (540_000, 6));
        body.txs.push(tx(2, ZERO32, Op::ProposalExecute2(proposal(c)), slot, 3));
    }
}

// Known answer for a destination log, independently emitted in Foundry.
fn consumed(id: B32) -> Value {
    let topic = EventKind::Consumed.topic0();
    let data = [address_word(&LINE), uint_word(0), id, address_word(&[0x33; 20])].concat();
    let log = EthEvent {
        line: 2,
        block_number: 96,
        log_index: 0,
        topics: vec![topic],
        data_length: 128,
        data,
    };
    let mut bytes = vec![];
    log.encode_into(&mut bytes);
    json!({"address":hex(&OPEN),"blockNumber":log.block_number,"topics":[hex(&topic)],"line":log.line,
           "logIndex":log.log_index,"data":hex(&log.data),"encoded":hex(&bytes),"leaf":hex(&log.leaf(&OPEN))})
}

fn after(c: &Chain, _: &Signers, slot: u64, row: &mut Value) {
    if slot == 436 {
        let bytes = unhex(row["system"][0].as_str().unwrap()).unwrap();
        let sig = Signature::from_bytes(&bytes[bytes.len() - 96..]).unwrap();
        row["systemUncompressed"] = json!(hex(&sig.serialize()));
    } else {
        assert!(row.get("system").is_none());
        row["system"] = json!([]);
    }
    if slot != 442 {
        return;
    }
    let e = typed::get::<typed::OutboxEntry, _>(&c.state, &state_keys::outbox_entry(0)).unwrap();
    assert_eq!(e.origin, proposal(c));
    assert_eq!(e.issuer, chain_tx::network::account());
    assert_eq!((e.kind, e.register_line, e.seq, e.prev_expires_at), (1, 2, 0, 0));
    let line = typed::get::<typed::EthLine, _>(&c.state, &state_keys::eth_line(2)).unwrap();
    assert_eq!(
        (line.account, line.state, line.proven_at, line.end_block),
        (OPEN, 2, 32, 0)
    );
    let log = consumed(e.entry_id);
    assert!(line.from_block <= log["blockNumber"].as_u64().unwrap());
    let fields = c
        .beside
        .finalized_commitment(&c.state, &c.sched, c.slot, c.height)
        .unwrap();
    let header = SignedBlockHeader::decode(&unhex(row["header"].as_str().unwrap()).unwrap()).unwrap();
    assert_eq!(header.block_root(), c.root);
    let payload = [
        tag("6529.OutboxCall.v1"),
        address_word(&LINE),
        address_word(&COUNTER),
        unhex32(COUNTER_CODE).unwrap(),
        uint_word(0),
        uint_word(0),
        uint_word(100_000),
        keccak256(&keccak256(b"increment()")[..4]),
        uint_word(0),
    ]
    .concat();
    assert_eq!(keccak256(&payload), e.data_hash);
    let mut evidence = json!({"entries":[{"index":0,"count":1,"siblings":[],"root":hex(&fields.outbox_root),"payload":hex(&payload),
        "entryId":hex(&e.entry_id),"issuerKind":e.issuer_kind,"issuer":hex(&e.issuer),
        "line":hex(&e.line),"policyHash":hex(&e.policy_hash),"kind":e.kind,"seq":e.seq,
        "dataHash":hex(&e.data_hash),"notBefore":e.not_before,"noticeSec":e.notice_sec,"origin":hex(&e.origin),
        "expiresAt":e.expires_at,"prevExpiresAt":e.prev_expires_at,"register":hex(&OPEN)}],
        "outboxIds":[hex(&e.entry_id)],"consumed":log});
    for (name, key) in [
        ("openRegister", state_keys::eth_line(2)),
        ("proposal", state_keys::proposal(&e.origin)),
        ("networkVotes", state_keys::network_votes(&e.origin)),
        ("outboxEntry", state_keys::outbox_entry(0)),
    ] {
        let p = StateProof {
            header_version: 1,
            header_fields_hash: header.fields_hash(),
            fields: fields.clone(),
            proof: c.state.prove(&key).unwrap(),
        };
        assert!(p.proof.value.is_some());
        let bytes = p.encode();
        StateProof::decode(&bytes).unwrap().verify(&c.root).unwrap();
        evidence[name] = json!(hex(&bytes));
    }
    row["networkEvidence"] = evidence;
}

// Continue from the last exported block. The validator verifies native
// attestations. The later state and receipt roots are synthetic placeholders.
fn settle(c: &mut Chain, signers: &Signers, expected: &Value, captured: &Value) {
    for key in ["address", "topics", "data"] {
        assert_eq!(captured[key], expected[key]);
    }
    let event = EthEvent {
        line: 2,
        block_number: 96,
        log_index: 0,
        topics: vec![unhex32(captured["topics"][0].as_str().unwrap()).unwrap()],
        data: unhex(captured["data"].as_str().unwrap()).unwrap(),
        data_length: 128,
    };
    let leaf = event.leaf(&OPEN);
    assert_eq!(hex(&leaf), expected["leaf"]);
    let delivery = EthEvents {
        number: 96,
        events: vec![event],
        first: 0,
        rest: no_events(),
    };
    let root = chain_tx::outbox::root_of(&c.beside.outbox);
    let e = typed::get::<typed::OutboxEntry, _>(&c.state, &state_keys::outbox_entry(0)).unwrap();
    // Foundry accepts slot 442 at slot 450 plus 12 seconds.
    let executed = T0 / 1000 + 450 * 3600 + 12 + u64::from(e.notice_sec);
    assert!(executed < e.expires_at);

    // Slot 618 advances the local roster after the gap. The 32-block grid
    // requires an intermediate head at 64 before the event at 96.
    for slot in 618..=621 {
        step(c, signers, slot, |chain, keys, slot, body| match slot {
            619 | 620 => {
                let (number, timestamp, events) = if slot == 619 {
                    (64u64, T0 / 1000 + 617 * 3600, no_events())
                } else {
                    (96, executed, eth_lines::events_root(&[leaf]))
                };
                let head = EthHead {
                    number,
                    timestamp,
                    hash: keccak256(&number.to_be_bytes()),
                    state_root: keccak256(b"local state"),
                    receipts_root: keccak256(b"local receipts"),
                };
                body.system.push(attest(chain, keys, slot, head, events));
            }
            621 => body.system.push(delivery.system_item()),
            _ => {}
        });
        assert_eq!(
            chain_state::records::exists(&c.state, &state_keys::outbox_entry(0)).unwrap(),
            slot != 621
        );
        assert_eq!(chain_tx::outbox::root_of(&c.beside.outbox), root);
    }
    let d = typed::get::<typed::EthDeliver, _>(&c.state, &state_keys::eth_deliver()).unwrap();
    let input = typed::get::<typed::EthInput, _>(&c.state, &state_keys::eth_input()).unwrap();
    assert_eq!((input.event_total, d.done_number, d.done_timestamp), (1, 96, executed));
    assert_eq!(
        chain_exec::eth::events::check(&c.state, &delivery)
            .unwrap()
            .unwrap_err(),
        eth_lines::head_refused(eth_lines::head_detail::NONE_LEFT)
    );
}

#[test]
fn checked_network() {
    let (mut h, mut c, signers) = history_with_state("network", network_schedule(), before, after, 482);
    assert_eq!(
        h["rules"]["scheduleRoot"],
        "0x0cf20d7e3a6be85fa40b08560c71a8f39b8105225753ef6db42d98c95cf52189"
    );
    let blocks = h["blocks"].as_array_mut().unwrap();
    let at = |slot: usize| &blocks[slot - 432];
    assert_ne!(at(449)["finalizedRoot"], at(442)["root"]);
    assert_eq!(at(450)["finalizedRoot"], at(442)["root"]);
    for slot in [437, 440, 441, 442] {
        let tx = &at(slot)["txs"][0];
        assert_eq!(tx["code"], 0);
        assert!(tx["feePaid"].as_u64().unwrap() > 0);
    }
    let evidence = blocks[442 - 432]
        .as_object_mut()
        .unwrap()
        .remove("networkEvidence")
        .unwrap();
    h.as_object_mut().unwrap().extend(evidence.as_object().unwrap().clone());
    if let Some(log) = std::env::var_os("CHECKED_NETWORK_LOG") {
        let captured: Value = serde_json::from_str(log.to_str().unwrap()).unwrap();
        settle(&mut c, &signers, &h["consumed"], &captured);
    }
    let path = std::env::var_os("CHECKED_NETWORK_OUTPUT").unwrap();
    std::fs::write(path, format!("{}\n", serde_json::to_string_pretty(&h).unwrap())).unwrap();
}
