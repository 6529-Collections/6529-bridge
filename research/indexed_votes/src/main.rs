//! Private, offline vote comparison for three pinned synthetic populations.
//! No externally supplied message or key, network traffic or key persistence.

use keccak256::{hash, wipe};
use lean_xmss::{
    LeanXmssExpandedSecretKey as Signing, LeanXmssPublicKey as Public,
    LeanXmssSignature as Signature, sign, verify,
};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{collections::HashSet, fs, path::PathBuf, thread, time::Instant};

type B = [u8; 32];
const START: u64 = 3208;
const DAY: u64 = 20747;
const ROW: usize = 2352;
fn w(n: u64) -> B {
    let mut x = [0; 32];
    x[24..].copy_from_slice(&n.to_be_bytes());
    x
}
fn h(tag: &str, a: &[B]) -> B {
    let mut d = hash(format!("6529.{tag}.v1").as_bytes()).to_vec();
    for x in a {
        d.extend_from_slice(x)
    }
    hash(&d)
}
fn decode(v: &Value) -> Vec<u8> {
    hex::decode(v.as_str().unwrap().trim_start_matches("0x")).unwrap()
}
fn root(v: &Value) -> B {
    decode(v).try_into().unwrap()
}
fn sha(data: &[u8]) -> String {
    hex::encode(Sha256::digest(data))
}
fn parallel_map<T: Send>(n: usize, f: impl Fn(usize) -> T + Sync) -> Vec<T> {
    thread::scope(|s| {
        let a = s.spawn(|| (0..n / 2).map(&f).collect::<Vec<_>>());
        let mut b = (n / 2..n).map(&f).collect::<Vec<_>>();
        let mut all = a.join().unwrap();
        all.append(&mut b);
        all
    })
}
fn new_key() -> Signing {
    let mut seed = [0; 32];
    getrandom::fill(&mut seed).expect("OS randomness unavailable");
    // Eight leaves for this synthetic epoch. The library wipes the expanded key on drop.
    let key = Signing::pruned(&seed, 3).unwrap();
    wipe(&mut seed);
    key
}
fn ms(t: Instant) -> f64 {
    t.elapsed().as_secs_f64() * 1000.
}
#[derive(Clone, Copy)]
struct Entry {
    id: B,
    weight: u64,
    flags: u8,
}
struct Slot {
    leaf: u32,
    slot: u64,
    digest: B,
    head: B,
    indices: Vec<usize>,
    due: usize,
}
fn message(cfg: B, grant: B, slot: &Slot, key: B) -> [u8; 40] {
    let digest = h(
        "NativeDuty",
        &[
            cfg,
            grant,
            w(1),
            w(slot.slot),
            key,
            w(slot.leaf.into()),
            slot.digest,
        ],
    );
    let mut out = [0; 40];
    out[..8].copy_from_slice(b"6529SHS1");
    out[8..].copy_from_slice(&digest);
    out
}
fn auth(row: &[u8], index: usize, leaf: u32, pk: &[u8], msg: &[u8; 40]) -> bool {
    if row.len() != ROW
        || row[..4] != (index as u32).to_be_bytes()
        || row[4..8] != leaf.to_be_bytes()
        || row[8..48] != *pk
        || row[48..88] != *msg
        || row[88..92] != leaf.to_be_bytes()
    {
        return false;
    }
    let public = Public::from_bytes(row[8..48].try_into().unwrap());
    let sig = Signature::from_bytes(row[88..].try_into().unwrap());
    sig.leaf_index() == leaf && verify(&public, msg, &sig)
}
fn run(n: usize, pin: &str, replay: bool, home: &std::path::Path) {
    let oracle = home.join("population").join(format!("{n}.json"));
    let raw = fs::read(oracle).unwrap();
    assert_eq!(sha(&raw), pin);
    let doc: Value = serde_json::from_slice(&raw).unwrap();
    let net = root(&doc["network"]);
    let roster = root(&doc["root"]);
    assert_eq!(net, hash(b"6529.RosterCostTest.network"));
    for (name, value) in [
        ("day", DAY),
        ("epoch", 401),
        ("firstSlot", START),
        ("slotsPerEpoch", 8),
        ("slotMs", 30000),
        ("keys", n as u64),
    ] {
        assert_eq!(doc[name], value)
    }
    let packed = decode(&doc["packed"]);
    assert_eq!(packed.len(), n * 73);
    assert_eq!(sha(&packed), doc["packedSha256"].as_str().unwrap());
    let entries: Vec<Entry> = packed
        .chunks_exact(73)
        .map(|s| Entry {
            id: s[..32].try_into().unwrap(),
            weight: u64::from_be_bytes(s[64..72].try_into().unwrap()),
            flags: s[72],
        })
        .collect();
    assert!(entries.windows(2).all(|a| a[0].id < a[1].id));
    assert!(entries.iter().all(|e| e.flags <= 2 && e.weight > 0));
    let sum = |flag: u8| {
        entries
            .iter()
            .filter(|e| e.flags == flag)
            .map(|e| e.weight)
            .sum::<u64>()
    };
    let x = sum(2);
    let f = sum(1);
    let total = x + f + sum(0);
    assert_eq!(doc["x"], x);
    assert_eq!(doc["w"], total);
    assert_eq!(doc["f"], f);
    let minimum = doc["minimumVote"].as_u64().unwrap();
    let block = |i: u64| h("StockVotes.Block", &[net, roster, w(i)]);
    let source = block(3200);
    let target = block(START);
    let mut seen = HashSet::new();
    let mut slots: Vec<Slot> = doc["committees"]
        .as_array()
        .unwrap()
        .iter()
        .enumerate()
        .map(|(j, groups)| {
            let slot = START + j as u64;
            let head = block(slot);
            let digest = h(
                "ChainVote",
                &[net, w(slot), head, w(400), source, w(401), target, roster],
            );
            let mut indices: Vec<usize> = groups
                .as_array()
                .unwrap()
                .iter()
                .flat_map(|g| g.as_array().unwrap())
                .map(|v| v.as_u64().unwrap() as usize)
                .collect();
            indices.sort_unstable();
            assert!(indices.iter().all(|&i| i < n && seen.insert(i)));
            Slot {
                leaf: j as u32,
                slot,
                digest,
                head,
                due: indices.len(),
                indices,
            }
        })
        .collect();
    assert_eq!((slots.len(), seen.len()), (8, n));
    let (missing_weight, omitted) = slots[..7]
        .iter()
        .flat_map(|s| s.indices.iter().copied())
        .filter(|&i| entries[i].flags == 2)
        .map(|i| (entries[i].weight, i))
        .min()
        .unwrap();
    let absent_slot = slots
        .iter()
        .find(|s| s.indices.contains(&omitted))
        .unwrap()
        .slot;
    for s in &mut slots {
        s.indices.retain(|&i| i != omitted);
    }
    let dir = home.join("public-v2").join(n.to_string());
    if !replay {
        fs::create_dir(&dir).expect("fresh output required")
    }
    let now = Instant::now();
    let keys = if replay {
        Vec::new()
    } else {
        parallel_map(n, |_| new_key())
    };
    let key_ms = ms(now);
    let activation = h("StockVotes.Activation", &[net, w(START)]);
    let schedule = h("StockVotes.Schedule", &[net, w(START), w(8), w(30000)]);
    let cfg = h(
        "NativeShsConfig",
        &[net, activation, schedule, w(START), w(1), w(1)],
    );
    let now = Instant::now();
    // ABI head includes domain, configuration, day, roster and the offset itself.
    let mut day = vec![cfg, w(DAY), roster, w(5 * 32), w(n as u64)];
    let mut grants = Vec::new();
    let mut seen_public = HashSet::new();
    let stored = if replay {
        fs::read(dir.join("grants.bin")).unwrap()
    } else {
        Vec::new()
    };
    for (i, e) in entries.iter().enumerate() {
        let public: [u8; 40] = if replay {
            stored[i * 136 + 32..i * 136 + 72].try_into().unwrap()
        } else {
            keys[i].public_key().to_bytes()
        };
        assert!(seen_public.insert(public));
        let placeholder = |role: u64| h("StockVotes.WithheldRole", &[net, roster, e.id, w(role)]);
        let proposal = placeholder(2);
        let randao = placeholder(3);
        day.push(h(
            "NativeShsGrant",
            &[e.id, w(START), w(8), hash(&public), proposal, randao],
        ));
        grants.extend_from_slice(&e.id);
        grants.extend_from_slice(&public);
        grants.extend_from_slice(&proposal);
        grants.extend_from_slice(&randao);
    }
    let grant = h("NativeShsDay", &day);
    let grant_ms = ms(now);
    if replay {
        assert_eq!(sha(&grants), sha(&stored));
        let saved: Value =
            serde_json::from_slice(&fs::read(dir.join("manifest.json")).unwrap()).unwrap();
        assert_eq!(saved["grantPin"], hex::encode(grant));
        assert_eq!(saved["configPin"], hex::encode(cfg));
    } else {
        fs::write(dir.join("grants.bin"), &grants).unwrap();
    }
    // Every key is scoped to this one sample. Only the selected physical
    // leaf may sign, including a last-slot duty included in the next epoch.
    let mut summary = Vec::new();
    let mut total_signed = 0;
    let mut active = 0u64;
    let mut counted = HashSet::new();
    let mut timely = 0u64;
    let mut sign_ms = 0.;
    let mut verify_ms = 0.;
    for s in &slots {
        let path = dir.join(format!("{}.bin", s.slot));
        let ids = &s.indices;
        let count = ids.len();
        let start = Instant::now();
        let data = if replay {
            fs::read(&path).unwrap()
        } else {
            let pieces = parallel_map(count, |offset| {
                let i = ids[offset];
                let leaf = u32::try_from(s.slot - START).unwrap();
                assert_eq!(leaf, s.leaf);
                let msg = message(cfg, grant, s, entries[i].id);
                let sig = sign(&keys[i], &msg, leaf);
                let mut row = Vec::with_capacity(ROW);
                row.extend_from_slice(&(i as u32).to_be_bytes());
                row.extend_from_slice(&leaf.to_be_bytes());
                row.extend_from_slice(&keys[i].public_key().to_bytes());
                row.extend_from_slice(&msg);
                row.extend_from_slice(&sig.to_bytes());
                row
            });
            pieces.concat()
        };
        let elapsed = if replay { 0. } else { ms(start) };
        sign_ms += elapsed;
        assert_eq!(data.len(), count * ROW);
        let start = Instant::now();
        let checked = parallel_map(count, |j| {
            let i = ids[j];
            let msg = message(cfg, grant, s, entries[i].id);
            let bytes = &data[j * ROW..(j + 1) * ROW];
            auth(bytes, i, s.leaf, &grants[i * 136 + 32..i * 136 + 72], &msg)
        });
        let mut weight = 0;
        let mut eligible = 0;
        for (&i, valid) in ids.iter().zip(checked) {
            assert!(valid, "invalid public vote");
            assert!(counted.insert(i));
            if entries[i].flags == 2 {
                weight += entries[i].weight;
                eligible += 1;
            }
        }
        let verify_slot = ms(start);
        verify_ms += verify_slot;
        if !replay {
            fs::write(&path, &data).unwrap();
        }
        total_signed += count;
        active += weight;
        if s.slot + 1 < 3216 {
            timely = active
        }
        summary.push(json!({"slot":s.slot,"included":s.slot+1,"leaf":s.leaf,"head":hex::encode(s.head),"nativeDigest":hex::encode(s.digest),
            "due":s.due,"signed":count,"eligible":eligible,"activeWeight":weight,"cumulativeActiveWeight":active,
            "signatureBytes":count*2264,"wireBytes":data.len(),"sha256":sha(&data),"signMs":elapsed,"verifyMs":verify_slot}));
    }
    drop(keys);
    assert_eq!(total_signed, n - 1);
    assert!(!counted.contains(&omitted));
    assert_eq!(active + missing_weight, x);
    assert_eq!(
        active - timely,
        summary[7]["activeWeight"].as_u64().unwrap()
    );
    let report = json!({"synthetic":true,"keys":n,"oracleSha256":pin,"day":DAY,"network":hex::encode(net),"roster":hex::encode(roster),
        "activation":hex::encode(activation),"schedule":hex::encode(schedule),"cutoverSlot":START,"domainVersion":1,"suiteId":1,
        "sourceEpoch":400,"sourceRoot":hex::encode(source),"targetEpoch":401,"targetRoot":hex::encode(target),"configPin":hex::encode(cfg),
        "firstSlot":START,"slotCount":8,"grantPin":hex::encode(grant),"grantsSha256":sha(&grants),"workerThreads":2,
        "w":total,"x":x,"f":f,"minimumVote":minimum,"omitted":{"slot":absent_slot,"index":omitted,"weight":missing_weight},
        "votes":total_signed,"signatureBytes":total_signed*2264,"wireBytes":total_signed*ROW,
        "timelyWeight":timely,"timelyJustified":timely>=minimum,"afterLate":active,"afterLateJustified":active>=minimum,
        "keyMs":key_ms,"grantMs":grant_ms,"signMs":sign_ms,"verifyMs":verify_ms,"slots":summary});
    if replay {
        println!("{}", report)
    } else {
        let bytes = serde_json::to_vec_pretty(&report).unwrap();
        fs::write(dir.join("manifest.json"), &bytes).unwrap();
        println!(
            "n={n} verified={total_signed} timely={timely} late={active} minimum={minimum} keyMs={key_ms:.2} signMs={sign_ms:.2} verifyMs={verify_ms:.2} manifest={}",
            sha(&bytes)
        );
    }
}
fn main() {
    let mut args = std::env::args_os().skip(1);
    let mode = args.next().expect("use verify or --generate-test-only");
    assert!(mode == "--generate-test-only" || mode == "verify");
    let home = PathBuf::from(args.next().expect("missing scratch root"));
    assert!(args.next().is_none());
    if mode == "--generate-test-only" {
        fs::create_dir(home.join("public-v2")).expect("fresh output required");
    }
    for (n, pin) in [
        (
            1000,
            "afee6e7ac6a471099405e3ee6a3d30526cd2dc3585e40f4a578ee03b1d647cd3",
        ),
        (
            2000,
            "86a304bc4c1ee252f8733b9ab45a068f0d70747de258a3428c31636e4c4b32b2",
        ),
        (
            4096,
            "805f38c459b90f85ed186b2f67326010ddcdd41423c15a5776fd0ea12e5f1c9f",
        ),
    ] {
        run(n, pin, mode == "verify", &home);
    }
}
