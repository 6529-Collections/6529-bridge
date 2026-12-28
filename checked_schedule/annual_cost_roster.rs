//! Synthetic population timings with the unmodified Validator roster and draw code.
//! Only temporary test key material is generated. This program never signs.
//! It does not run the native registry, consensus or an Ethereum verifier.

use blst::min_pk::{PublicKey, SecretKey};
use chain_exec::consensus::{committees, ffg, roster, RosterEntry};
use chain_exec::typed::Roster;
use chain_tx::consensus::{validator_key_id, VOTE_ITEM_FIXED};
use chain_tx::hash::{hex, keccak256, Abi};
use chain_tx::rules::{Rules, SECTION_VOTES};
use serde_json::{json, Value};
use std::time::Instant;

const DAY: u32 = 20_746;
const SIZES: [usize; 13] = [
    5, 6, 16, 32, 64, 128, 512, 1_000, 1_024, 1_601, 2_000, 4_096, 13_796,
];
const REPEATS: u64 = 9;

fn fixture(index: usize) -> RosterEntry {
    let seed = Abi::tagged("6529.RosterCostTest.v1")
        .uint(index as u128)
        .hash();
    let public = SecretKey::key_gen(&seed, &[])
        .unwrap()
        .sk_to_pk()
        .to_bytes();
    let mut account = keccak256(&public);
    account[..12].fill(0);
    RosterEntry {
        account,
        key_id: validator_key_id(&public),
        pubkey: public,
        weight: 1_000,
        active: true,
        first: false,
    }
}

fn record(day: u32, entries: &[RosterEntry]) -> Roster {
    let n = entries.len() as u32;
    let top = roster::top_of(entries).unwrap();
    let w = entries.iter().map(|e| e.weight).sum();
    let x = entries.iter().filter(|e| e.active).map(|e| e.weight).sum();
    let f = entries.iter().filter(|e| e.first).map(|e| e.weight).sum();
    Roster {
        roster_root: roster::root(day, n, &top, w, x, f),
        top,
        keys: n,
        accounts: n,
        w,
        x,
        f,
        flags: 0,
    }
}

fn timed<T>(run: impl FnOnce() -> T) -> (T, u64) {
    let start = Instant::now();
    let result = run();
    (result, start.elapsed().as_nanos() as u64)
}

fn trial(source: &[RosterEntry], n: usize, rules: &Rules) -> Value {
    assert!(n > 0 && n <= rules.max_roster_keys as usize);
    let mut entries = source[..n].to_vec();
    entries.sort_unstable_by_key(|e| e.key_id);
    let counts = (
        rules.slots_per_epoch,
        rules.committee_cap,
        rules.max_committees_per_slot,
    );
    let k = committees::per_slot(n as u32, counts.0, counts.1, counts.2);
    let base = record(DAY, &entries);
    let mut reweighted = entries.clone();
    for (i, e) in reweighted.iter_mut().enumerate() {
        e.weight += (i % 101 + 1) as u64;
    }
    let weights = record(DAY + 1, &reweighted);
    let mut replaced = entries.clone();
    replaced[0] = RosterEntry {
        active: false,
        first: true,
        ..source[n]
    };
    replaced.sort_unstable_by_key(|e| e.key_id);
    let changed = record(DAY + 1, &replaced);
    assert_eq!(changed.f, 1_000);
    assert_eq!(changed.x, base.w - 1_000);
    assert_ne!(changed.roster_root, weights.roster_root);
    assert!(roster::verify_list(DAY + 1, &weights, &replaced).is_err());
    assert!(roster::verify_list(DAY + 1, &changed, &reweighted).is_err());
    let threshold = base.w * 2 / 3;
    let day = ffg::Weights {
        w: base.w,
        x: base.x,
        f: base.f,
    };
    assert!(!ffg::justified(threshold, day, rules));
    assert!(ffg::justified(threshold + 1, day, rules));
    let mut samples = Vec::new();
    let mut max_members = 0;
    let mut max_per_slot = 0;
    for epoch in 1..=REPEATS {
        let (_, base_ns) = timed(|| roster::verify_list(DAY, &base, &entries).unwrap());
        let (_, weight_ns) = timed(|| roster::verify_list(DAY + 1, &weights, &reweighted).unwrap());
        let (_, change_ns) = timed(|| roster::verify_list(DAY + 1, &changed, &replaced).unwrap());
        let (assignments, draw_ns) = timed(|| {
            committees::EpochDraw {
                epoch,
                first_slot: epoch * u64::from(counts.0),
                day: DAY,
                slots_per_epoch: counts.0,
                n: n as u32,
                k,
                seed: committees::seed(&rules.network_id, epoch, &[41; 32]),
            }
            .committees()
        });
        let mut assigned = vec![false; n];
        for slot in &assignments {
            assert_eq!(slot.len(), k as usize);
            max_per_slot = max_per_slot.max(slot.iter().map(Vec::len).sum::<usize>());
            for committee in slot {
                max_members = max_members.max(committee.len());
                assert!(committee.len() <= counts.1 as usize);
                for &position in committee {
                    assert!(!assigned[position as usize]);
                    assigned[position as usize] = true;
                }
            }
        }
        assert!(assigned.iter().all(|&v| v));
        samples.push(json!({"base_ns":base_ns,"weight_ns":weight_ns,
                            "membership_ns":change_ns,"draw_ns":draw_ns}));
    }
    assert_eq!(max_per_slot, n.div_ceil(counts.0 as usize));
    // Stream only public fixture points. The caller keeps sizes and timings.
    let points: Vec<_> = entries
        .iter()
        .map(|e| {
            let pk = PublicKey::key_validate(&e.pubkey).unwrap();
            json!([
                hex(&e.account),
                hex(&e.key_id),
                hex(&e.pubkey),
                hex(&pk.serialize())
            ])
        })
        .collect();
    json!({
        "n":n,"per_slot":k,"max_members":max_members,"samples":samples,"points":points,
        "max_slot_members":max_per_slot,
        "day":DAY,"root":hex(&base.roster_root),"w":base.w,"x":base.x,"f":base.f,
        "weights_root":hex(&weights.roster_root),"replacement_root":hex(&changed.roster_root),
        "replacement": {
            "account":hex(&source[n].account), "id":hex(&source[n].key_id), "public":hex(&source[n].pubkey),
            "point":hex(&PublicKey::key_validate(&source[n].pubkey).unwrap().serialize())
        }
    })
}

fn main() {
    let rules = Rules::v1(keccak256(b"6529.RosterCostTest.network"));
    assert_eq!(
        (rules.max_roster_keys, rules.slot_ms, rules.slots_per_epoch),
        (13_796, 30_000, 8)
    );
    assert_eq!(
        (rules.committee_cap, rules.max_committees_per_slot),
        (200, 16)
    );
    assert_eq!(VOTE_ITEM_FIXED, 254);
    assert_eq!(rules.section_cap(SECTION_VOTES).max_bytes, 6_144);
    assert_eq!(rules.block_max_bytes, 16_384);
    let keys: Vec<_> = (0..=rules.max_roster_keys as usize).map(fixture).collect();
    for count in SIZES {
        println!("{}", trial(&keys, count, &rules));
    }
}
