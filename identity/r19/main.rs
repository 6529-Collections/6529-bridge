//! Offline integration test for the public validator's pinned proof route.
mod state;

use chain_api::api_mode::{
    http::{Limits, Request, Response},
    routes, Binding, Config, Hub, Point, Side, Views,
};
use chain_exec::ratings::{ALL, NIC, REP};
use chain_exec::typed::{self, AddressBinding, Principal, RatingTotal};
use chain_state::{keys, State, StateCommitment, StateProof, TreeProof};
use chain_tx::{
    champions::PRINCIPAL_FOUNDER,
    hash::{hex, keccak256, unhex, B32, ZERO32},
    outbox::outbox_root,
    rules::{Rules, DAY_MS},
    schedule::{released_through_eighteen, schedule_root, Entry, Schedule},
};
use serde_json::{json, Value};
use state::{P, Q};
use std::{path::PathBuf, sync::Arc};

const NET: B32 = [7; 32];

fn native_time(height: u64) -> u64 {
    1_800_000_000_000 + height * 3_600_000
}

fn clock() -> Arc<Schedule> {
    let mut rows = released_through_eighteen();
    let prior = Schedule::new(rows.clone(), NET);
    let last = rows.last().unwrap();
    let slot = last.activation_slot + DAY_MS / u64::from(prior.rules_at(last.activation_slot).unwrap().slot_ms);
    rows.push(Entry::new(19, Rules::draft_entry(), slot, last.activation_time_ms + DAY_MS));
    let clock = Schedule::rule19_devnet(rows, NET);
    assert_eq!(clock.check(), Vec::<String>::new());
    Arc::new(clock)
}

// The test supplies the header and the hub's finalized view. Neither is a finality proof.
fn side(state: &State, clock: &Schedule, height: u64) -> Side {
    let time_ms = native_time(height);
    let slot = clock.slot_at_ms(time_ms).unwrap();
    assert_eq!(clock.slot_start_ms(slot), Some(time_ms));
    let (app_state_root, registration_root) = state.roots();
    let fields = StateCommitment {
        network_id: NET,
        rule_version: clock.rules_at(slot).unwrap().version,
        height,
        native_time: time_ms,
        epoch: clock.epoch(slot).unwrap(),
        app_state_root,
        registration_root,
        outbox_root: outbox_root(&[]),
        rule_schedule_root: schedule_root(clock.activated(slot)),
        ..StateCommitment::default()
    };
    assert_eq!(fields.rule_version, 19);
    let header_fields_hash = keccak256(format!("identity fixture {height}").as_bytes());
    let header_version = 1;
    let root = StateProof {
        header_version,
        header_fields_hash,
        fields: fields.clone(),
        proof: state.prove(&keys::principal(&P)).unwrap(),
    }
    .block_root();
    let binding = Some(Binding { header_version, header_fields_hash, fields });
    Side { state: state.fork(), at: Point { height, slot, root, time_ms }, binding }
}

fn request(hub: &Hub, height: u64, key: &[u8]) -> Response {
    let path = format!("/v1/proof/{}?at=finalized&height={height}", hex(key));
    let limits = Limits::of(&Config::new("127.0.0.1:0".parse().unwrap(), PathBuf::new()));
    routes::handle(hub, &Request::get(&path), &limits)
}

// Decode only a member's verified bytes. typed::get on an absent record would
// return an all-zero struct, which would hide the difference tested here.
fn answer(key: &[u8], value: &[u8]) -> Value {
    match keys::family_of(key).unwrap() {
        keys::family::ADDRESS_BINDING => {
            let b: AddressBinding = typed::from_value(value).unwrap();
            json!({"principalId":hex(&b.principal_id), "via":b.via, "cid":hex(&b.cid),
                   "boundCycle":b.bound_cycle, "index":b.index})
        }
        keys::family::PRINCIPAL => {
            let p: Principal = typed::from_value(value).unwrap();
            json!({"status":p.status, "kind":p.kind, "flags":p.flags, "wallets":p.wallets,
                   "countsAsActive":p.counts_as_active()})
        }
        keys::family::RATING_TOTAL => {
            let r: RatingTotal = typed::from_value(value).unwrap();
            json!({"sum":r.sum.to_string(), "raters":r.raters.to_string()})
        }
        _ => panic!("unrequested record family"),
    }
}

fn read(hub: &Hub, at: Point, key: &[u8]) -> Value {
    let response = request(hub, at.height, key);
    assert_eq!(response.status, 200);
    let body = response.json();
    let stamp = &body["read"];
    let data = &body["data"];
    assert_eq!(stamp["at"], "finalized");
    assert_eq!(stamp["network"], hex(&NET));
    assert_eq!(stamp["height"], at.height);
    assert_eq!(stamp["root"], hex(&at.root));
    assert_eq!(data["blockRoot"], hex(&at.root));
    assert_eq!(data["stateProofBlockRoot"], hex(&at.root));
    assert_eq!(data["key"], hex(key));

    let bytes = unhex(data["stateProof"].as_str().unwrap()).unwrap();
    let proof = StateProof::decode(&bytes).unwrap();
    proof.verify(&at.root).unwrap();
    assert_eq!(proof.encode(), bytes);
    assert_eq!(proof.fields.network_id, NET);
    assert_eq!(proof.fields.height, at.height);
    assert_eq!(proof.fields.native_time, at.time_ms);
    assert_eq!(proof.proof.state_key, key);
    assert_eq!(data["treeProof"], hex(&proof.proof.encode()));
    assert_eq!(data["treeRoot"], hex(&proof.fields.app_state_root));
    assert_eq!(data["member"], proof.proof.value.is_some());
    let value = proof.proof.value.as_deref();
    assert_eq!(data["record"]["value"], json!(value.map(hex)));
    let decoded = value.map(|v| answer(key, v));
    if let Some(fields) = &decoded {
        for (name, field) in fields.as_object().unwrap() {
            // countsAsActive is derived. Principal v1 omits the flags byte.
            if name == "countsAsActive" || (name == "flags" && field == 0) {
                continue;
            }
            assert_eq!(&data["record"]["valueFields"][name], field);
        }
    }
    json!({
        "key":data["key"], "value":data["record"]["value"], "member":data["member"],
        "stateProof":data["stateProof"], "treeProof":data["treeProof"],
        "terminal":proof.proof.terminal, "answer":decoded
    })
}

// Width and schema samples are synthetic records, outside the rating history.
fn extremes(state: &mut State) {
    for (matter, category, sum) in [(NIC, ZERO32, i128::MAX), (REP, ALL, i128::MIN)] {
        let key = keys::rating_total(1, &P, matter, &category);
        typed::put(state, &key, &RatingTotal { sum, raters: u64::MAX }).unwrap();
    }
    for id in [P, Q] {
        let key = keys::principal(&id);
        let mut p = typed::get::<Principal, _>(state, &key).unwrap();
        if id == P {
            p.flags = PRINCIPAL_FOUNDER;
        } else {
            p.status = Principal::MERGING;
            p.merged_into = P;
        }
        typed::put(state, &key, &p).unwrap();
    }
}

fn unavailable(clock: &Arc<Schedule>, state: &State) -> Value {
    let key = keys::rating_total(1, &P, NIC, &ZERO32);
    let hub = Hub::local();
    let mut finalized = side(state, clock, 4);
    finalized.binding = None;
    let mut changed = state.fork();
    state::seed(&mut changed, 6, native_time(6));
    let head = side(&changed, clock, 6);
    let head_root = head.at.root;
    hub.set_views(Views {
        head,
        finalized,
        above: vec![],
        schedule: clock.clone(),
        network_id: NET,
        made_ms: native_time(6),
    });

    let missing = request(&hub, 4, &key);
    assert_eq!(missing.status, 200);
    let data = &missing.json()["data"];
    assert_eq!(data.get("stateProof"), Some(&Value::Null));
    let tree = TreeProof::decode(&unhex(data["treeProof"].as_str().unwrap()).unwrap()).unwrap();
    tree.verify(&state.roots().0).unwrap();
    let gone = request(&hub, 2, &key);
    assert_eq!(gone.status, 409);
    assert_eq!(gone.json()["error"]["code"], "height_gone");
    // Despite at=finalized, pinned_views falls back to the head at this height.
    let head_only = request(&hub, 6, &key);
    assert_eq!(head_only.status, 200);
    let head_body = head_only.json();
    assert_eq!(head_body["read"]["at"], "head");
    let bytes = unhex(head_body["data"]["stateProof"].as_str().unwrap()).unwrap();
    let proof = StateProof::decode(&bytes).unwrap();
    proof.verify(&head_root).unwrap();
    assert!(proof.verify(&hub.views().unwrap().finalized.at.root).is_err());
    json!({
        "key":hex(&key),
        "missingHeader":{"height":4, "treeProof":data["treeProof"], "stateProof":data["stateProof"]},
        "unavailable":{"height":2, "status":gone.status, "code":gone.json()["error"]["code"]},
        "headOnly":{"read":head_body["read"], "stateProof":head_body["data"]["stateProof"]}
    })
}

#[test]
fn export_identity() {
    let clock = clock();
    let mut state = State::new();
    let mut keys = Vec::new();
    let mut out = json!({"revision":"r19-local-v1", "evidence":"fixed-root",
                         "validator":"bd0c6069bf03b4440a83034741d14a91654fd318"});
    for (name, height) in [("initial", 4), ("changed", 6), ("removed", 8), ("rebound", 10), ("limits", 12)] {
        if name == "limits" {
            extremes(&mut state);
        } else {
            keys = state::seed(&mut state, height, native_time(height));
            keys.push(("categoryB", keys::rating_total(1, &Q, REP, &[0xcc; 32])));
        }
        if name == "initial" {
            out["failures"] = unavailable(&clock, &state);
        }
        let finalized = side(&state, &clock, height);
        let at = finalized.at;
        let fields = &finalized.binding.as_ref().unwrap().fields;
        let mut snapshot = json!({
            "networkId":hex(&NET), "height":height, "nativeTime":at.time_ms, "slot":at.slot,
            "ruleVersion":fields.rule_version, "ruleScheduleRoot":hex(&fields.rule_schedule_root),
            "blockRoot":hex(&at.root), "stateCommitment":hex(&fields.hash()),
            "appStateRoot":hex(&fields.app_state_root), "outboxRoot":hex(&fields.outbox_root)
        });
        let hub = Hub::local();
        hub.set_views(Views {
            head: side(&state, &clock, height),
            finalized,
            above: vec![],
            schedule: clock.clone(),
            network_id: NET,
            made_ms: at.time_ms,
        });
        for (label, key) in &keys {
            snapshot[*label] = read(&hub, at, key);
        }
        out[name] = snapshot;
    }
    for wallet in ["bindingA", "bindingB"] {
        assert_eq!(out["initial"][wallet]["answer"]["principalId"], hex(&P));
    }
    assert_eq!(out["initial"]["bindingC"]["answer"]["principalId"], hex(&Q));
    assert_eq!(out["initial"]["bindingD"]["member"], false);
    assert_eq!(out["initial"]["nicA"]["answer"]["sum"], "100");
    assert_eq!(out["initial"]["nicB"]["answer"], json!({"sum":"0", "raters":"2"}));
    assert_eq!(out["initial"]["repB"]["member"], false);
    assert_eq!(out["initial"]["repA"]["answer"], json!({"sum":"200", "raters":"2"}));
    assert_eq!(out["initial"]["categoryA"]["answer"], json!({"sum":"125", "raters":"1"}));
    assert_eq!(out["changed"]["nicA"]["answer"]["sum"], "-1");
    assert_eq!(out["removed"]["bindingB"]["member"], false);
    assert_eq!(out["rebound"]["bindingB"]["answer"]["principalId"], hex(&Q));
    assert_eq!(out["limits"]["principalB"]["answer"]["countsAsActive"], false);
    assert_eq!(out["limits"]["nicA"]["answer"]["sum"], i128::MAX.to_string());
    assert_eq!(out["limits"]["repA"]["answer"]["sum"], i128::MIN.to_string());
    assert_eq!(out["limits"]["repA"]["answer"]["raters"], u64::MAX.to_string());

    let bytes = format!("{}\n", serde_json::to_string_pretty(&out).unwrap()).into_bytes();
    if let Some(path) = std::env::var_os("R19_IDENTITY_OUTPUT") {
        use std::io::Write;
        std::fs::File::create_new(path).unwrap().write_all(&bytes).unwrap();
    } else {
        let path = std::env::var_os("R19_IDENTITY_EXPECTED").expect("path to vectors.json");
        assert!(std::fs::read(path).unwrap() == bytes, "identity vectors differ");
    }
}
