//! Synthetic decision, totals, settings and register. The validator counts,
//! closes and exports the result. Direct handler calls do not prove admission.
use chain_exec::{
    decisions::{self, count, entry, export},
    handlers::Cx,
    jobs, outbox,
    typed::{
        self, AuthorEntries, Decision, DecisionEntryAt, DecisionExport, DecisionExportHead, Entry, EthLine,
        OutboxEntry, ResultExport, ResultRecord,
    },
    Block, EntryOrdinal, Params, Signer,
};
use chain_state::{keys, State};
use chain_tx::{
    delivery_ops as ops,
    eth_lines::{self, EthLineRole},
    hash::{hex, keccak256, tag, uint_word, B32},
    header::TxHeader,
    ids, outbox as ob,
    rules::Rules,
};
use serde_json::json;

const WAVE: B32 = [0x57; 32];
const DECISION: B32 = [0x44; 32];
const D: u64 = 1_799_999_999_123;
const REGISTER: [u8; 20] = [2; 20];

fn seed(s: &mut State) {
    let mut d = Decision {
        wave_id: WAVE,
        status: decisions::status::PUBLISHED,
        phase: decisions::phase::OPEN,
        origin: decisions::NATIVE,
        next_result_time: D,
        active_entries: 3,
        ..Default::default()
    };
    d.config.kind = decisions::RANK;
    d.config.first_result = D;
    d.config.winners_per_result = 2;
    d.config.outcome_template_hash = keccak256(b"local Wave outcome");
    typed::put(s, &keys::decision(&DECISION), &d).unwrap();
    let at = entry::At {
        height: 98,
        tau: D - 1000,
        ordinal: &EntryOrdinal::new(),
    };
    for (i, score) in [-7i128, -15, 99].into_iter().enumerate() {
        let entry_id = [i as u8 + 1; 32];
        let author = [i as u8 + 10; 32];
        let mut e = Entry {
            decision_id: DECISION,
            author,
            list_index: i as u32,
            origin: decisions::NATIVE,
            status: decisions::entry_status::ACTIVE,
            version: 1,
            ..Default::default()
        };
        entry::change(s, &at, &entry_id, &mut e, &d, score).unwrap();
        typed::put(s, &keys::entry(&entry_id), &e).unwrap();
        typed::put(
            s,
            &keys::decision_entry_at(&DECISION, i as u32),
            &DecisionEntryAt { entry_id },
        )
        .unwrap();
        typed::put(
            s,
            &keys::author_entries(&DECISION, &author),
            &AuthorEntries { active: 1 },
        )
        .unwrap();
    }
    let set = DecisionExport {
        export_line: [0x58; 20],
        export_notice_sec: 3600,
        export_window_sec: 86400,
        from_occurrence: 0,
    };
    typed::put(s, &keys::decision_export(&DECISION, 1), &set).unwrap();
    typed::put(s, &keys::decision_export_head(&DECISION), &DecisionExportHead { v: 1 }).unwrap();
    let register = EthLine {
        account: REGISTER,
        state: eth_lines::state::LIVE,
        role: EthLineRole::CONSUMPTION_REGISTER,
        ..Default::default()
    };
    typed::put(s, &keys::eth_line(2), &register).unwrap();
}

#[test]
fn wave_result() {
    let mut rules = Rules::rule19_devnet([7; 32]);
    rules.eth_chain_id = 31337;
    rules.outbox_open_register = 2;
    let p = Params::lone(rules);
    let mut s = State::new();
    seed(&mut s);
    let block = Block {
        height: 100,
        time_ms: 1_800_000_000_000,
    };
    let cx = Cx {
        header: &TxHeader::default(),
        tx_id: &keccak256(b"local decision export"),
        signer: &Signer::PreIdentity { address: [0x11; 20] },
        block: &block,
        params: &p,
        tdh: &chain_exec::tdh::HeldLists::new(),
        rosters: &chain_exec::consensus::NoRosters,
        meter: &chain_exec::meter::Meter::unlimited(),
        fee: None,
        entry_ordinal: &EntryOrdinal::new(),
        cosigners: &[],
        signer_key: None,
        signed: &[],
    };
    let prices = count::CountPrices::of(&p.rules.prices());
    let request = ops::DecisionExport {
        decision_id: DECISION,
        d: D,
    };
    ops::check_export(&request).unwrap();
    assert!(
        !count::settle_step(&mut s, cx.meter, &prices, block.height, block.time_ms, &DECISION, 1)
            .unwrap()
            .closed
    );
    assert_eq!(
        jobs::export(&mut s, &cx, &request),
        Err(chain_exec::Fail::field(chain_tx::codes::RESULT_NOT_EXPORTABLE, 2))
    );
    assert_eq!(outbox::count(&s).unwrap(), 0);
    assert!(
        count::settle_step(&mut s, cx.meter, &prices, block.height, block.time_ms, &DECISION, 2)
            .unwrap()
            .closed
    );
    jobs::export(&mut s, &cx, &request).unwrap();
    let r: ResultRecord = typed::get(&s, &keys::result(&DECISION, D)).unwrap();
    assert!(export::exported(&r));
    assert_eq!((r.winners[0].score, r.winners[1].score), (99, -7));
    let rid = ids::result_id(&DECISION, D);
    let pending: ResultExport = typed::get(&s, &keys::result_export(&rid)).unwrap();
    assert_eq!((pending.index, pending.status), (0, jobs::PENDING_X));
    let e: OutboxEntry = typed::get(&s, &keys::outbox_entry(0)).unwrap();
    assert_eq!((e.kind, e.hook_ref, e.register_line), (ob::kind::DECISION, rid, 2));
    let mut acc = ob::acc();
    outbox::catch_up(&s, &mut acc).unwrap();
    let root = ob::root_of(&acc);
    assert_eq!(root, ob::outbox_root(&[e.entry_id]));
    let mut ce = (r.winners.len() as u32).to_be_bytes().to_vec();
    for w in &r.winners {
        ce.extend(w.entry_id);
        ce.push(w.rank);
        ce.extend(w.score.to_be_bytes());
    }
    let winners = export::winners_hash(&r);
    assert_eq!(winners, keccak256(&ce));
    let payload = [
        tag("6529.OutboxDecision.v1"),
        DECISION,
        uint_word(D.into()),
        r.outcome_hash,
        winners,
    ]
    .concat();
    assert_eq!(keccak256(&payload), e.data_hash);
    let v = json!({
        "networkId": hex(&p.rules.network_id), "destinationChainId": p.rules.eth_chain_id,
        "ruleVersion": p.rules.version, "height": block.height, "timeMs": block.time_ms,
        "deliveryOpen": p.rules.delivery_open, "acceptsDecisionExport": p.rules.accepts_op(0x0d09, 1),
        "directHandler": true, "testOnlyLineAdmission": true, "pending": pending.status,
        "waveId": hex(&WAVE), "decisionId": hex(&DECISION), "dMs": D,
        "resultId": hex(&rid), "outcomeHash": hex(&r.outcome_hash), "winnersCE": hex(&ce),
        "winnersHash": hex(&winners), "payload": hex(&payload), "root": hex(&root),
        "entryId": hex(&e.entry_id), "entry": {
            "index": pending.index, "issuerKind": e.issuer_kind, "issuer": hex(&e.issuer),
            "policyHash": hex(&e.policy_hash), "line": hex(&e.line), "seq": e.seq,
            "kind": e.kind, "dataHash": hex(&e.data_hash), "notBefore": e.not_before,
            "noticeSec": e.notice_sec, "expiresAt": e.expires_at, "origin": hex(&e.origin),
            "register": hex(&REGISTER)
        }
    });
    std::fs::write(
        std::env::var("R19_WAVE_FILE").unwrap(),
        serde_json::to_string_pretty(&v).unwrap() + "\n",
    )
    .unwrap();
}
