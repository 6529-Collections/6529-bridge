// Included inside the pinned validator's NFT test module, where its fixtures live.
mod mirror_trace {
    use super::*;
    use chain_tx::eth_lines::events_root;
    use serde_json::Value as Json;

    const PERSON: B32 = [44; 32];
    const BURNER: B32 = [45; 32];
    const WAIT: u64 = 2_592_000_000;

    fn bytes(v: &Json) -> Vec<u8> {
        let hex = v.as_str().unwrap();
        assert_eq!(hex.len() % 2, 0);
        (0..hex.len()).step_by(2).map(|i| u8::from_str_radix(&hex[i..i + 2], 16).unwrap()).collect()
    }

    fn event(v: &Json, line: u16, block_number: u64) -> EthEvent {
        let topics = v["topics"].as_array().unwrap().iter().map(|v| bytes(v).try_into().unwrap()).collect();
        let data = bytes(&v["data"]);
        EthEvent { line, block_number, log_index: 0, topics, data_length: data.len() as u32, data }
    }

    fn export_case(case: &Json) -> (State, Rules, u64, u64) {
        let serial = case["serial"].as_u64().unwrap();
        let q = case["quantity"].as_u64().unwrap();
        let (mut s, mut r) = state_for(serial);
        r.eth_chain_id = 31337;
        let body = vec![
            Value::Uint(1),
            Value::b32(&W),
            Value::Uint(1),
            Value::Uint(serial.into()),
            Value::Uint(q.into()),
            Value::b32(&address_word(&[6; 20])),
        ];
        call(&mut s, &r, 5, tx::EXPORT, body, 1_200_000).unwrap();
        let entry = typed::get::<OutboxEntry, _>(&s, &keys::outbox_entry(0)).unwrap();
        assert_eq!((entry.kind, entry.seq, entry.register_line), (7, 0, 1));
        assert_eq!(entry.data_hash.as_slice(), bytes(&case["payloadHash"]));
        assert_eq!(entry.entry_id.as_slice(), bytes(&case["entryId"]));
        let t: Transit = required(&s, TRANSIT, &transit(1, 1), 2).unwrap();
        assert_eq!(t.id.as_slice(), bytes(&case["asset"]));
        assert_eq!((t.serial, t.q, t.index, t.expiry), (serial, q, 0, 87600));
        assert_eq!(excluded(&s), q);
        (s, r, serial, q)
    }

    fn excluded(s: &State) -> u64 {
        typed::get::<NftClass, _>(s, &keys::nft_class(&W, 1)).unwrap().excluded_qty
    }

    // Supply a synthetic Ethereum head. The validator checks the event chain and applies the hooks.
    fn deliver(s: &mut State, r: &Rules, n: u64, e: EthEvent, now: u64, expected: &str) {
        let line = e.line;
        let root = events_root(&[e.leaf(&[line as u8; 20])]);
        let number = n * 32;
        let timestamp = now / 1000 - 1;
        let head = EthHead { number, timestamp, ..Default::default() };
        typed::put(s, &keys::eth_input(), &EthInput { seq: n - 1, head, ..Default::default() }).unwrap();
        lines::on_commit(s, r, number, timestamp, &root).unwrap();
        let item = EthEvents { number, first: 0, events: vec![e], rest: no_events() };
        let block = crate::Block { height: BLOCK.height + n, time_ms: now };
        let ran = crate::eth::events::apply_item(s, &item, r, &block).unwrap().unwrap();
        assert_eq!(ran.handled, vec![(line, expected)]);
        assert!(crate::eth::events::apply_item(s, &item, r, &block).unwrap().is_err());
    }

    struct Claim {
        wallet: u8,
        principal: B32,
        quantity: u64,
        floor: u128,
    }

    impl Claim {
        fn take(&self, s: &mut State, r: &Rules, serial: u64, now: u64) -> Result<(), Fail> {
            let address = [self.wallet; 20];
            let params = Params::lone(r.clone());
            let h = TxHeader {
                principal: self.principal,
                key_id: address_word(&address),
                key_type: 1,
                fee_mode: 3,
                ..Default::default()
            };
            let signer = Signer::Wallet { address };
            let block = crate::Block { time_ms: now, ..BLOCK };
            let context = Cx { block: &block, ..cx(&h, &signer, &params) };
            let body = Value::Struct(vec![
                Value::Uint(1),
                Value::b32(&W),
                Value::Uint(1),
                Value::Uint(serial.into()),
                Value::Uint(1),
                Value::b32(&PERSON),
                Value::b32(&address_word(&[8; 20])),
                Value::Uint(self.quantity.into()),
                Value::Uint(0),
                Value::Uint(self.floor),
                Value::b32(&ZERO32),
            ]);
            crate::handlers::r19_bridge::run(s, &context, tx::RETURN, &body)
        }
    }

    fn cases() -> Vec<Json> {
        serde_json::from_str(include_str!(env!("MIRROR_TRACE"))).unwrap()
    }

    #[test]
    fn burn_and_return() {
        for case in cases() {
            let (mut s, r, serial, q) = export_case(&case);
            let line = case["line"].as_u64().unwrap() as u16;
            bind_test_person(&mut s, 7, PERSON);
            bind_test_person(&mut s, 8, BURNER);
            let named = Claim { wallet: 7, principal: PERSON, quantity: 1, floor: 50 };
            let fallback = Claim { wallet: 8, principal: BURNER, quantity: 1, floor: 50 };
            // An arrival alone must not release native units without mint confirmation.
            let mut missing_mint = s.copy_full();
            deliver(&mut missing_mint, &r, 3, event(&case["burns"][0], line, 70), 1_400_000, "NFT burn");
            assert_eq!(named.take(&mut missing_mint, &r, serial, 1_400_001), Err(Fail::field(0x34b7, 8)));
            assert_eq!(excluded(&missing_mint), q);
            deliver(&mut s, &r, 3, event(&case["consumed"], 1, 70), 1_400_000, "executed");
            assert_eq!(named.take(&mut s, &r, serial, 1_400_001), Err(Fail::field(0x1002, 7)));
            let burns = case["burns"].as_array().unwrap();
            deliver(&mut s, &r, 4, event(&burns[0], line, 100), 1_500_000, "NFT burn");
            assert_eq!(fallback.take(&mut s, &r, serial, 1_500_001), Err(Fail::field(0x1004, 6)));
            let wrong = Claim { wallet: 8, ..named };
            assert_eq!(wrong.take(&mut s, &r, serial, 1_500_001), Err(err(0x2101)));
            if serial == 0 {
                deliver(&mut s, &r, 5, event(&burns[1], line, 130), 1_600_000, "NFT burn");
                let high = Claim { floor: 51, ..named };
                assert_eq!(high.take(&mut s, &r, serial, 1_600_001), Err(Fail::field(0x34b5, 10)));
                let excess = Claim { quantity: 4, ..named };
                assert_eq!(excess.take(&mut s, &r, serial, 1_600_001), Err(Fail::field(0x34b7, 8)));
            }
            named.take(&mut s, &r, serial, 1_700_000).unwrap();
            assert_eq!(excluded(&s), q - 1);
            let holding = |s: &State, a| {
                typed::get::<crate::typed::Holding, _>(s, &keys::holding(&W, 1, &address_word(&[a; 20]))).unwrap()
            };
            let h = holding(&s, 7);
            assert_eq!((h.quantity, h.avg_basis, h.avg_acquired_ms), (1, 50, 1_700_000));
            if serial != 0 {
                let u = typed::get::<Unit, _>(&s, &keys::unit(&W, 1, serial)).unwrap();
                assert_eq!(
                    (u.status, u.holder, u.basis, u.acquired_ms),
                    (Unit::HELD, address_word(&[7; 20]), 50, 1_700_000)
                );
            } else {
                let at = 1_600_000 + WAIT;
                let rest = Claim { quantity: 2, ..fallback };
                assert_eq!(rest.take(&mut s, &r, 0, at - 1), Err(Fail::field(0x1004, 6)));
                rest.take(&mut s, &r, 0, at).unwrap();
                let h = holding(&s, 8);
                assert_eq!((h.quantity, h.avg_basis, h.avg_acquired_ms), (2, 50, at));
                let abroad: Abroad = required(&s, ABROAD, &pair(1, &market::class_id(&W, 1)), 2).unwrap();
                assert_eq!((abroad.minted, abroad.basis.lo, abroad.basis.hi), (1, 50, 0));
                assert_eq!(holding(&s, 5).quantity, 6);
            }
            assert_eq!(named.take(&mut s, &r, serial, 1_700_000 + WAIT), Err(Fail::field(0x1002, 7)));
            assert_eq!(excluded(&s), case["remaining"]["6"].as_u64().unwrap());
            let b: Bridge = required(&s, BRIDGE, &[1], 1).unwrap();
            assert_eq!((b.executed, b.burned, b.taken, b.faults), (q, q - excluded(&s), q - excluded(&s), 0));
        }
    }

    #[test]
    fn reclaim_after_coverage() {
        for case in cases() {
            let (mut s, r, serial, q) = export_case(&case);
            let reclaim =
                |s: &mut State, who| call(s, &r, who, tx::RECLAIM, vec![Value::Uint(1), Value::Uint(1)], 90_000_000);
            assert_eq!(reclaim(&mut s, 6), Err(Fail::field(0x1004, 2)));
            for through in [87599, 87600] {
                let mut register = lines::line(&s, 1).unwrap().unwrap();
                register.state = state::DRAINED;
                register.done_timestamp = through;
                typed::put(&mut s, &keys::eth_line(1), &register).unwrap();
                if through == 87599 {
                    assert_eq!(reclaim(&mut s, 5), Err(Fail::field(0x34b4, 2)));
                    assert_eq!(excluded(&s), q);
                } else {
                    reclaim(&mut s, 5).unwrap();
                }
            }
            assert_eq!(reclaim(&mut s, 5), Err(Fail::field(0x1002, 2)));
            assert_eq!(excluded(&s), 0);
            let owner = address_word(&[5; 20]);
            let work = typed::get::<Work, _>(&s, &keys::work(&W)).unwrap();
            let h = Holder::read(&s, &W, 1, &work, &owner).unwrap();
            let total = if serial == 0 { 10 } else { 1 };
            let age = u128::from(total) * 89_999_000;
            assert_eq!((h.holding.quantity, h.holding.avg_basis), (total, 50));
            assert_eq!((h.holding.avg_acquired_ms, h.holding.qty_ms), (1000, age));
            for o in [h.work, h.collection.unwrap()] {
                assert_eq!((o.avg_acquired_ms, o.qty_ms), (1000, age));
            }
            if serial != 0 {
                let u = typed::get::<Unit, _>(&s, &keys::unit(&W, 1, serial)).unwrap();
                assert_eq!((u.status, u.holder, u.acquired_ms, u.basis), (Unit::HELD, owner, 1000, 50));
            }
        }
    }
}
