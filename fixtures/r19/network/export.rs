// Included in chain-exec's paid_dispatch tests at the pinned validator revision.
// Step::pay verifies the envelope, charges fees and checks the nonce.
mod bridge_network {
    use super::*;
    use chain_tx::hash::{hex, list_top, uint_word};
    use serde_json::{json, Value as Json};

    const BASE: u64 = 1_800_000_000_000;
    const LINE: [u8; 20] = [0x19; 20];
    const REGISTER: [u8; 20] = [2; 20];
    const WEIGHTS: [u64; 3] = [400, 200, 400];

    fn voter(i: usize) -> Wallet {
        match i {
            0 => actor(),
            1 => Wallet::from_seed(b"bridge 200"),
            2 => Wallet::from_seed(b"bridge 400"),
            _ => unreachable!(),
        }
    }

    // The roster snapshot is a fixture, as in the validator's own handler tests.
    struct Seats;
    impl RosterLists for Seats {
        fn len(&self, _: u32) -> Result<u32, ExecError> {
            Ok(3)
        }
        fn entry(&self, _: u32, _: u32) -> Result<RosterEntry, ExecError> {
            panic!("snapshot required")
        }
        fn entry_at(&self, _: u32, root: &B32, i: u32) -> Result<RosterEntry, ExecError> {
            assert_eq!(*root, top());
            Ok(RosterEntry {
                key_id: [(i + 1) as u8; 32],
                pubkey: [0; 48],
                account: voter(i as usize).key_id(),
                weight: WEIGHTS[i as usize],
                first: false,
                active: true,
            })
        }
    }

    struct Run {
        params: Params,
        s: State,
        ms: u64,
        nonce: u64,
    }

    fn step(params: &Params, ms: u64) -> Step<'_> {
        Step {
            params,
            roster: Some(&Seats),
            first_height: 100,
            ms,
            weight: 0,
        }
    }

    impl Run {
        fn submit(&mut self, op: Op, code: u16) {
            step(&self.params, self.ms).pay(&mut self.s, op, self.nonce, code);
            self.nonce += 1;
            self.ms += 1_000;
        }
        fn vote(&mut self, id: B32, i: usize) -> Json {
            let wallet = voter(i);
            let digest = approvals::direct_digest(&self.params.rules.network_id, &id, &stored(&self.s, &id));
            let proof = wallet.sign(&digest);
            let entry = ApprovalEntry {
                form: 1,
                account: wallet.key_id(),
                indices: vec![i as u32],
                proof: proof.to_vec(),
                co_proofs: vec![],
            };
            self.submit(
                Op::ProposalApprove2(ProposalApprove2 {
                    proposal_id: id,
                    entries: vec![entry],
                }),
                0,
            );
            json!({"seat": i, "account": hex(&wallet.key_id()), "weight": WEIGHTS[i],
                   "digest": hex(&digest), "signature": hex(&proof), "total": stored(&self.s, &id).sums[0].sum})
        }
        fn verdict(&self, id: B32) -> Verdict {
            verdict(&stored(&self.s, &id), &self.params.rules, self.ms).unwrap()
        }
        fn decide(&mut self, action: NetworkAction, delayed: bool) -> (OutboxEntry, Json) {
            let day = (self.ms / 86_400_000) as u32;
            typed::put(
                &mut self.s,
                &keys::roster(day),
                &Roster {
                    keys: 3,
                    top: top(),
                    x: 1000,
                    w: 1000,
                    ..Default::default()
                },
            )
            .unwrap();
            let index = crate::outbox::count(&self.s).unwrap();
            let original = action.encode().unwrap();
            let id = step(&self.params, self.ms).propose(&mut self.s, action, self.nonce);
            self.nonce += 1;
            self.ms += 1_000;
            let first = self.vote(id, 0);
            assert_eq!(self.verdict(id), Verdict::BelowThreshold);
            self.submit(Op::ProposalExecute2(id), codes::RULE_NOT_MET);
            assert_eq!(crate::outbox::count(&self.s).unwrap(), index);
            let second = self.vote(id, if delayed { 1 } else { 2 });
            if delayed {
                assert_eq!(self.verdict(id), Verdict::StartWait);
                let queued = self.ms;
                self.submit(Op::ProposalExecute2(id), 0);
                assert_eq!(stored(&self.s, &id).queued_ms, queued);
                let due = queued + self.params.rules.network_delay_ms;
                self.ms = due - 1;
                assert_eq!(self.verdict(id), Verdict::Waiting);
                self.submit(Op::ProposalExecute2(id), codes::RULE_NOT_MET);
                assert_eq!(crate::outbox::count(&self.s).unwrap(), index);
                self.ms = due;
            }
            assert_eq!(self.verdict(id), Verdict::Run);
            if index == 0 {
                let mut missing = self.s.fork();
                records::remove(&mut missing, &keys::eth_line(2)).unwrap();
                step(&self.params, self.ms).pay(
                    &mut missing,
                    Op::ProposalExecute2(id),
                    self.nonce,
                    codes::REGISTER_NOT_LIVE,
                );
                assert_eq!(crate::outbox::count(&missing).unwrap(), 0);
                assert_eq!(stored(&missing, &id).status, Proposal::OPEN);
            }
            let run_ms = self.ms;
            self.submit(Op::ProposalExecute2(id), 0);
            let p = stored(&self.s, &id);
            assert_eq!(p.status, Proposal::EXECUTED);
            assert_eq!(p.sums[0].sum, if delayed { 600 } else { 800 });
            let kind = if p.op_type == CALL {
                eth_outbox::kind::CALL
            } else {
                eth_outbox::kind::VOID
            };
            let e = read_request(&self.s, &self.params.rules, index, id, kind);
            let row = json!({
                "index": index, "proposalId": hex(&id), "opType": p.op_type,
                "action": hex(&original), "storedAction": hex(&p.action), "actionHash": hex(&p.action_hash),
                "votes": [first, second], "snapshotDay": p.snapshot_day, "snapshotTotal": p.snapshot_total,
                "verdicts": if delayed {vec!["BelowThreshold","StartWait","Waiting","Run"]} else {vec!["BelowThreshold","Run"]},
                "createdMs": p.created_ms, "queuedMs": p.queued_ms, "executedMs": run_ms,
                "entryId": hex(&e.entry_id), "issuerKind": e.issuer_kind, "issuer": hex(&e.issuer),
                "line": hex(&e.line), "policyHash": hex(&e.policy_hash), "kind": kind, "seq": e.seq,
                "dataHash": hex(&e.data_hash), "notBefore": e.not_before, "noticeSec": e.notice_sec,
                "expiresAt": e.expires_at, "prevExpiresAt": e.prev_expires_at, "register": hex(&REGISTER)
            });
            (e, row)
        }
    }

    fn call(seq: u64, target: [u8; 20], code: B32, value: u128, data: &[u8]) -> NetworkAction {
        NetworkAction {
            pair: (CALL, 1),
            body: Value::Struct(vec![
                Value::Bytes(LINE.to_vec()),
                Value::Bytes(LINE.to_vec()),
                Value::Bytes(target.to_vec()),
                Value::b32(&code),
                Value::Uint(value),
                Value::Uint(0),
                Value::Uint(100_000),
                Value::b32(&keccak256(data)),
                Value::Bytes(data.to_vec()),
                Value::Uint(0),
                Value::Uint(604_800),
                Value::Uint(86_400),
                Value::Uint(seq.into()),
            ]),
        }
    }

    fn consume(run: &mut Run, ids: &[B32]) -> Json {
        use crate::eth::{events, lines};
        use crate::typed::EthInput;
        use chain_tx::eth_input::{no_events, EthHead};
        use chain_tx::eth_lines::{events_root, EthEvent, EthEvents, EventKind};
        let s = &mut run.s;
        let rules = &run.params.rules;
        let mut input = EthInput {
            seq: 1,
            head: EthHead {
                number: 64,
                timestamp: BASE / 1000,
                ..Default::default()
            },
            ..Default::default()
        };
        typed::put(s, &keys::eth_input(), &input).unwrap();
        lines::open(s, rules).unwrap();
        let mut logs = vec![];
        let mut carried = vec![];
        let captured: Vec<Json> = serde_json::from_str(&std::env::var("NETWORK_LOGS").unwrap()).unwrap();
        assert!(captured.len() == 3 || captured.is_empty());
        for (pos, i) in [2usize, 0, 3].into_iter().enumerate() {
            let expected = [
                address_word(&LINE),
                uint_word(i as u128),
                ids[i],
                address_word(&[0x33; 20]),
            ]
            .concat();
            let topic = EventKind::Consumed.topic0();
            let data = if captured.is_empty() {
                // First pass supplies known answers for the Foundry test.
                expected
            } else {
                let actual = &captured[pos];
                assert_eq!(actual["address"], hex(&REGISTER));
                assert_eq!(actual["topics"], json!([hex(&topic)]));
                let raw = unhex(actual["data"].as_str().unwrap()).unwrap();
                assert_eq!(raw, expected);
                raw
            };
            logs.push(json!({"index": i, "topic": hex(&topic), "data": hex(&data)}));
            carried.push(EthEvent {
                line: 2,
                block_number: 70 + pos as u64 * 4,
                log_index: 0,
                topics: vec![topic],
                data_length: 128,
                data,
            });
        }
        let root = events_root(&carried.iter().map(|e| e.leaf(&REGISTER)).collect::<Vec<_>>());
        let at = run.ms / 1000 + 604_900;
        input.seq = 2;
        input.head = EthHead {
            number: 96,
            timestamp: at,
            ..Default::default()
        };
        typed::put(s, &keys::eth_input(), &input).unwrap();
        lines::on_commit(s, rules, 96, at, &root).unwrap();
        let item = EthEvents {
            number: 96,
            first: 0,
            events: carried,
            rest: no_events(),
        };
        let block = crate::Block {
            height: 100 + run.nonce,
            time_ms: at * 1000,
        };
        let ran = events::apply_item(s, &item, rules, &block).unwrap().unwrap();
        assert_eq!(ran.handled, vec![(2, "executed"); 3]);
        assert!(ran.leaf.is_some());
        assert!(events::apply_item(s, &item, rules, &block).unwrap().is_err());
        for i in 0..4 {
            assert_eq!(records::exists(s, &keys::outbox_entry(i)).unwrap(), i == 1);
        }
        json!({"logs": logs, "eventsRoot": hex(&root), "handled": ran.handled})
    }

    #[test]
    fn export_network_trace() {
        let mut params = Params::new(Rules::rule19_devnet([7; 32]));
        params.rules.outbox_open_register = 2;
        params.rules.eth_chain_id = 31337;
        let mut s = funded(&params, &params);
        let mut reg = typed::get::<EthLine, _>(&s, &keys::eth_line(2)).unwrap();
        assert_eq!(reg.account, REGISTER);
        reg.from_block = 65;
        typed::put(&mut s, &keys::eth_line(2), &reg).unwrap();
        let mut run = Run {
            params,
            s,
            ms: BASE,
            nonce: 0,
        };
        let code = keccak256(&unhex(&std::env::var("NETWORK_COUNTER_RUNTIME").unwrap()).unwrap());
        let data = &keccak256(b"increment()")[..4];
        let (first, a) = run.decide(call(0, [0x29; 20], code, 0, data), true);
        let (second, b) = run.decide(call(1, [0x29; 20], code, 0, data), false);
        let (void, c) = run.decide(eth_void(1, second.entry_id), false);
        let (payment, d) = run.decide(call(2, [0x39; 20], ZERO32, 15, &[]), false);
        let ids = [first.entry_id, second.entry_id, void.entry_id, payment.entry_id];
        let mut acc = eth_outbox::acc();
        crate::outbox::catch_up(&run.s, &mut acc).unwrap();
        assert_eq!(acc.root(), eth_outbox::outbox_root(&ids));
        let mut rows = [a, b, c, d];
        for (i, row) in rows.iter_mut().enumerate() {
            let other = if i < 2 { &ids[2..] } else { &ids[..2] };
            row["siblings"] = json!([hex(&ids[i ^ 1]), hex(&list_top(other))]);
        }
        let trace = json!({
            "network": hex(&run.params.rules.network_id), "rule": run.params.rules.version,
            "missingRegisterCode": codes::REGISTER_NOT_LIVE, "belowThresholdCode": codes::RULE_NOT_MET, "destination": run.params.rules.eth_chain_id,
            "height": 100 + run.nonce - 1, "sourceTime": run.ms / 1000 - 1,
            "counterCodeHash": hex(&code), "calldata": hex(data),
            "outboxRoot": hex(&acc.root()), "entries": rows,
            "consumed": consume(&mut run, &ids)
        });
        println!("NETWORK_TRACE {trace}");
    }
}
