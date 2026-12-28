// Offline example for chain-exec at bd0c606. The synthetic state never processes a block.
use chain_exec::daily::{export_acc, TdhDailyApply};
use chain_exec::levels::{self, LevelInputs};
use chain_exec::ratings::{cap, ALL, REP};
use chain_exec::tdh::{HeldLists, Lists, TdhLeaf};
use chain_exec::typed::{from_value, put, AddressBinding, BoundAt, Meta, Principal, RatingTotal, Record, TdhDay};
use chain_exec::{bindings, tdh};
use chain_state::{keys, State, StateCommitment, StateProof};
use chain_tx::hash::{hex, keccak256, B32};
use chain_tx::ids::{asset_fake6529, DAILY_NETWORK_ID};
use chain_tx::ops::TARGET_PRINCIPAL;
use chain_tx::Rules;
use serde_json::{json, Value};

const P: B32 = [0xaa; 32];
const Q: B32 = [0xbb; 32];
const A: [u8; 20] = [0x11; 20];
const B: [u8; 20] = [0x22; 20];
const C: [u8; 20] = [0x33; 20];

fn day(state: &mut State, lists: &mut HeldLists, cycle: u32, consolidated: u64) -> (TdhDailyApply, Value) {
    let pair = |wallet, wallet_tdh| TdhLeaf {
        wallet,
        cid: [0xc1; 32],
        identity_tdh: consolidated,
        wallet_tdh,
        wallet_count: 2,
    };
    let leaves = vec![
        pair(A, 60),
        pair(B, 40),
        TdhLeaf { wallet: C, cid: [0xc2; 32], identity_tdh: 12, wallet_tdh: 12, wallet_count: 1 },
    ];
    let rows: Vec<_> = leaves
        .iter()
        .map(|l| {
            json!({
                "wallet": hex(&l.wallet), "cid": hex(&l.cid), "identityTDH": l.identity_tdh.to_string(),
                "walletTDH": l.wallet_tdh.to_string(), "walletCount": l.wallet_count,
            })
        })
        .collect();
    let d = lists.insert_lists(cycle, Lists { leaves, ..Lists::default() }).unwrap();
    let boundary = u64::from(cycle) * 86_400;
    let h = TdhDailyApply {
        cycle_day: cycle,
        boundary,
        tdh_rule_id: [1; 32],
        cutoff_number: u64::from(cycle),
        cutoff_hash: [cycle as u8; 32],
        cutoff_timestamp: boundary - 12,
        wallet_root: d.wallet_root,
        wallet_count: d.wallet_count,
        identity_count: 2,
        total_tdh: consolidated + 12,
        token_root: [5; 32],
        token_count: 3,
        changes_root: d.changes_root,
        pairs_root: d.pairs_root,
        actors_root: d.actors_root,
        ..Default::default()
    };
    put(state, &keys::tdh_day(cycle), &h.record()).unwrap();
    put(state, &keys::meta(), &Meta { tdh_cycle_current: cycle }).unwrap();
    (
        h,
        json!({
            "cycle": cycle, "boundary": boundary.to_string(), "tdhRuleId": hex(&h.tdh_rule_id),
            "cutoffNumber": h.cutoff_number.to_string(), "cutoffHash": hex(&h.cutoff_hash),
            "cutoffTimestamp": h.cutoff_timestamp.to_string(), "walletRoot": hex(&h.wallet_root),
            "walletCount": h.wallet_count, "identityCount": h.identity_count,
            "totalTDH": h.total_tdh.to_string(), "tokenRoot": hex(&h.token_root),
            "tokenCount": h.token_count, "wallets": rows,
        }),
    )
}

// Check each read under the same synthetic app root. There is no finalized header.
fn opened<T: Record>(s: &State, key: &[u8]) -> Option<T> {
    let proof = s.prove(key).unwrap();
    assert_eq!(proof.state_key, key);
    proof.verify(&s.roots().0).unwrap();
    proof.value.map(|v| from_value(&v).unwrap())
}

fn snapshot(s: &State, lists: &HeldLists, header: &TdhDailyApply, name: &str) -> Value {
    let cycle = tdh::current_day(s).unwrap().unwrap().day;
    assert_eq!(cycle, header.cycle_day);
    assert_eq!(opened::<Meta>(s, &keys::meta()).unwrap().tdh_cycle_current, cycle);
    assert_eq!(opened::<TdhDay>(s, &keys::tdh_day(cycle)).unwrap(), header.record());
    let principals = [P, Q].map(|p| {
        let principal = opened::<Principal>(s, &keys::principal(&p)).unwrap();
        let wallets: Vec<_> = bindings::bound_wallets(s, &p)
            .unwrap()
            .iter()
            .enumerate()
            .map(|(i, w)| {
                let binding = opened::<AddressBinding>(s, &keys::address_binding(w)).unwrap();
                assert_eq!(opened::<BoundAt>(s, &keys::bound_at(&p, i as u8)).unwrap().address, *w);
                assert_eq!((binding.principal_id, binding.index), (p, i as u8));
                hex(w)
            })
            .collect();
        assert_eq!(wallets.len(), usize::from(principal.wallets));
        let x = levels::inputs_now(s, lists, &p).unwrap();
        assert_eq!(cap::cap(s, lists, &p).unwrap(), x.tdh);
        let total = opened::<RatingTotal>(s, &keys::rating_total(TARGET_PRINCIPAL, &p, REP, &ALL));
        assert_eq!(x.rep, total.as_ref().map_or(0, |r| r.sum));
        // Proposed payload only. No key, schema ID or rule activation is assigned.
        let mut payload = x.level().to_be_bytes().to_vec();
        payload.extend_from_slice(&1u32.to_be_bytes());
        payload.extend_from_slice(&cycle.to_be_bytes());
        json!({
            "principal": hex(&p), "bound": wallets, "repPresent": total.is_some(),
            "repCount": total.map(|r| r.raters.to_string()),
            "rep": x.rep.to_string(), "principalTDH": x.tdh.to_string(),
            "score": x.raw().to_string(), "derivedLevel": x.level(), "proposedPayloadV1": hex(&payload),
        })
    });
    json!({"case": name, "cycle": cycle, "appStateRoot": hex(&s.roots().0), "principals": principals})
}

// Use the validator's proof codec under an explicitly synthetic header.
fn proofs(s: &State, rules: &Rules, header: &TdhDailyApply, acc: B32, height: u64, native_time: u64) -> Value {
    let (app_state_root, registration_root) = s.roots();
    let fields = StateCommitment {
        network_id: rules.network_id,
        rule_version: rules.version,
        height,
        native_time,
        app_state_root,
        registration_root,
        tdh_export_hash: header.daily_cycle_root(),
        tdh_export_acc: acc,
        ..Default::default()
    };
    let proof = |key: Vec<u8>| StateProof {
        header_version: chain_tx::block::HEADER_VERSION,
        header_fields_hash: keccak256(format!("standing fixture {height}").as_bytes()),
        fields: fields.clone(),
        proof: s.prove(&key).unwrap(),
    };
    let meta = proof(keys::meta());
    let day = proof(keys::tdh_day(header.cycle_day));
    let root = meta.block_root();
    for item in [&meta, &day] {
        let decoded = StateProof::decode(&item.encode()).unwrap();
        decoded.verify(&root).unwrap();
        let mut changed = decoded;
        changed.fields.tdh_export_hash = [0; 32];
        assert!(changed.verify(&root).is_err());
    }
    json!({
        "networkId": hex(&fields.network_id), "ruleVersion": fields.rule_version,
        "height": height, "nativeTime": native_time, "blockRoot": hex(&root),
        "appStateRoot": hex(&app_state_root), "tdhExportHash": hex(&fields.tdh_export_hash),
        "tdhExportAcc": hex(&acc), "metaProof": hex(&meta.encode()), "dayProof": hex(&day.encode()),
        "metaValue": hex(meta.proof.value.as_ref().unwrap()), "dayValue": hex(day.proof.value.as_ref().unwrap()),
    })
}

fn main() {
    let rules = Rules::rule19_devnet([7; 32]);
    assert_eq!(rules.version, 19);
    let mut s = State::new();
    let mut lists = HeldLists::new();
    for p in [P, Q] {
        put(&mut s, &keys::principal(&p), &Principal { kind: 1, status: 1, ..Default::default() }).unwrap();
    }
    let (h1, day1) = day(&mut s, &mut lists, 1, 91);
    for (p, w, cid) in [(P, A, 0xc1), (P, B, 0xc1), (Q, C, 0xc2)] {
        bindings::bind(&mut s, &p, &w, AddressBinding::CLUSTER, [cid; 32], 1, 1, &asset_fake6529()).unwrap();
    }
    let rep = keys::rating_total(TARGET_PRINCIPAL, &P, REP, &ALL);
    put(&mut s, &rep, &RatingTotal { sum: 200, raters: 2 }).unwrap();
    let mut cases = vec![snapshot(&s, &lists, &h1, "complete")];
    let mut acc = export_acc();
    let r1 = h1.daily_cycle_root();
    acc.push(r1);
    let proof1 = proofs(&s, &rules, &h1, acc.root(), 1, 100_000_000);
    put(&mut s, &rep, &RatingTotal { sum: -55, raters: 2 }).unwrap();
    cases.push(snapshot(&s, &lists, &h1, "rating_changed"));
    bindings::unbind(&mut s, &P, &B, 100_000_000, &lists).unwrap();
    assert!(bindings::binding_of(&s, &B).unwrap().is_none());
    cases.push(snapshot(&s, &lists, &h1, "partial"));
    bindings::bind(&mut s, &Q, &B, AddressBinding::CLUSTER, [0xc2; 32], 1, 2, &asset_fake6529()).unwrap();
    cases.push(snapshot(&s, &lists, &h1, "rebound"));
    let (h2, day2) = day(&mut s, &mut lists, 2, 125);
    cases.push(snapshot(&s, &lists, &h2, "rollover"));
    assert!(levels::inputs_now(&s, &HeldLists::new(), &P).is_err());
    assert!(levels::inputs_on_day(&s, &lists, 3, &P).unwrap().is_none());
    assert_eq!(levels::inputs_on_day(&s, &lists, 1, &P).unwrap().unwrap().tdh, 54);
    let r2 = h2.daily_cycle_root();
    acc.push(r2);
    let proof2 = proofs(&s, &rules, &h2, acc.root(), 3, 185_000_000);
    let borders = [
        (-1, 0),
        (-1, 25_000_000),
        (0, 25_000_000),
        (-1, 26_000_000),
        (0, 26_000_000),
        (i128::MIN, 0),
        (i128::MAX, 1),
        (0, u128::MAX),
    ]
    .map(|(rep, tdh)| {
        let x = LevelInputs { rep, tdh };
        json!({"rep": rep.to_string(), "principalTDH": tdh.to_string(),
               "score": x.raw().to_string(), "derivedLevel": x.level()})
    });
    let result = json!({
        "schema": "standing-reference-v1", "evidence": "synthetic-fixed-roots",
        "validator": "bd0c6069bf03b4440a83034741d14a91654fd318",
        "network": hex(&rules.network_id), "ruleVersion": rules.version,
        "dailyNetwork": hex(&DAILY_NETWORK_ID), "cycleRoots": [hex(&r1), hex(&r2)],
        "tdhExportAcc": hex(&acc.root()), "days": [day1, day2], "snapshots": cases,
        "proofs": [proof1, proof2],
        "levelCases": borders, "storedLevel": null, "principalTDHCommitment": null,
    });
    let encoded = serde_json::to_string_pretty(&result).unwrap() + "\n";
    let path = std::env::args_os().nth(1).expect("reference JSON path");
    if std::env::args().nth(2).as_deref() == Some("--write") {
        std::fs::write(path, encoded).unwrap();
    } else {
        assert!(std::fs::read(path).unwrap() == encoded.as_bytes(), "reference changed");
    }
}
