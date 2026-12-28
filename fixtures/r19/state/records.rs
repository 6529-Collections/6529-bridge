// Read detached Validator vectors through the native record and StateProof codecs.
// The tree, header and checkpoint metadata are synthetic. No block was produced.
use chain_state::{keys, records, State, StateCommitment, StateProof, StateWrite};
use chain_tx::hash::{hex, keccak256, unhex, B32};
use chain_tx::{ids, schema::Value};
use serde_json::{json, Value as Json};
use std::{env, fs, path::Path};

fn vector(dir: &Path, name: &str) -> Json {
    serde_json::from_slice(&fs::read(dir.join(name)).unwrap()).unwrap()
}

fn bytes(x: &Json) -> Vec<u8> {
    unhex(x.as_str().unwrap()).unwrap()
}

fn main() {
    let dir = env::args_os().nth(1).unwrap();
    let dir = Path::new(&dir);
    let mut state = State::new();

    // results_with_votes::a_count_split_any_way_writes_one_result compares
    // the record with settledHeight zeroed. Restore the supplied height.
    let decisions = vector(dir, "vectors-decisions.json");
    let split = &decisions["settleChunks"][0];
    assert_eq!(split["split"], json!([10]));
    let height = split["settledHeight"].as_u64().unwrap();
    assert_eq!(height, 123);
    let tx = keccak256(b"rv7 decisions tx chunks");
    let decision = ids::object_id(&tx, 0, ids::kind::DECISION);
    let at = 1_795_000_000_000 + 86_400_000;
    let result = keys::result(&decision, at);
    let mut fields =
        records::decode_value_at(&result, &bytes(&split["resultButSettledHeight"])).unwrap();
    assert_eq!(fields[5].as_uint(), Some(0));
    fields[5] = Value::Uint(height.into());
    state
        .set(
            &result,
            records::encode_value(keys::family::RESULT, fields).unwrap(),
        )
        .unwrap();

    // Keep the six numbered units in class 3 from one handler snapshot.
    let nft = vector(dir, "vectors-nft.json");
    let snapshot = &nft["nftHandlers"]["steps"][65]["after"]["records"];
    let work: B32 = unhex("0xc3f51d4e0d0a397d0142ab24dd73c6e8b66f77d22b704effdb503c61c2eeccc2")
        .unwrap()
        .try_into()
        .unwrap();
    for serial in 1..=6 {
        let key = keys::unit(&work, 3, serial);
        let row = snapshot
            .as_array()
            .unwrap()
            .iter()
            .find(|row| bytes(&row[0]) == key)
            .unwrap();
        let unit = bytes(&row[1]);
        records::decode_value_at(&key, &unit).unwrap();
        state.set(&key, unit).unwrap();
    }

    let (app_state_root, registration_root) = state.roots();
    let fields = StateCommitment {
        network_id: [7; 32],
        rule_version: 19,
        height,
        native_time: at + 30_000,
        epoch: 16,
        app_state_root,
        registration_root,
        ..Default::default()
    };
    let prove = |key: &[u8]| StateProof {
        header_version: chain_tx::block::HEADER_VERSION,
        header_fields_hash: keccak256(b"detached state decoder vectors"),
        fields: fields.clone(),
        proof: state.prove(key).unwrap(),
    };
    let root = prove(&result).block_root();
    let opening = |key: &[u8], expected: bool| {
        let encoded = prove(key).encode();
        let check = StateProof::decode(&encoded).unwrap();
        check.verify(&root).unwrap();
        assert_eq!(check.proof.state_key, key);
        assert_eq!(check.proof.value.is_some(), expected);
        hex(&encoded)
    };
    let units: Vec<_> = [1, 2, 4, 7]
        .map(|serial| opening(&keys::unit(&work, 3, serial), serial != 7))
        .into();
    let snapshot = json!({
        "scope": "Detached records in a synthetic state, no native finality",
        "blockRoot": hex(&root), "stateRoot": hex(&fields.hash()),
        "decision": hex(&decision), "outcome": opening(&result, true),
        "work": hex(&work), "unitSerials": [1, 2, 4, 7], "unitProofs": units,
    });
    println!("{}", serde_json::to_string_pretty(&snapshot).unwrap());
}
