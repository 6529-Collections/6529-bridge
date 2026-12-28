//! A synthetic stock-clock daily roster oracle. This uses the Validator's
//! unmodified commitments, list checker, finality predicate and epoch draw.
//! No signing, registry simulation, imported identities or real authorities.

use blst::min_pk::{PublicKey, SecretKey};
use chain_exec::consensus::{committees, ffg, roster, RosterEntry};
use chain_exec::typed::Roster;
use chain_tx::consensus::validator_key_id;
use chain_tx::hash::{hex, keccak256, tag, uint_word, Abi, B32};
use chain_tx::rules::Rules;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const SIZES: [usize; 9] = [6, 7, 32, 128, 512, 1_000, 1_601, 2_000, 4_096];
const DAY: u32 = 20_747;
const EPOCH: u64 = 401;
const MIX: B32 = [0x29; 32];

fn fixture(i: usize) -> RosterEntry {
    // The deterministic test key is dropped immediately. Only the public
    // encoding enters the native list checker and no secret is exported.
    let key_material = Abi::tagged("6529.StockPopulation.Fixture.v1")
        .uint(i as u128)
        .hash();
    let pubkey = SecretKey::key_gen(&key_material, &[])
        .unwrap()
        .sk_to_pk()
        .to_bytes();
    assert_eq!(PublicKey::key_validate(&pubkey).unwrap().to_bytes(), pubkey);
    // Every eighth account group starts with two slices sharing both flags.
    let owner = if i % 8 == 1 { i - 1 } else { i };
    let mut account = Abi::tagged("6529.StockPopulation.Account.v1")
        .uint(owner as u128)
        .hash();
    account[..12].fill(0);
    let first = owner % 23 == 2;
    let active = !first && owner % 19 != 3;
    let sample = [2300, 2500, 2000, 2400, 1700, 1600, 1500];
    let weight = if i < sample.len() {
        sample[i]
    } else {
        let draw = Abi::tagged("6529.StockPopulation.Weight.v1")
            .uint(i as u128)
            .hash();
        1_000 + u64::from_be_bytes(draw[..8].try_into().unwrap()) % 40_000
    };
    RosterEntry {
        account,
        key_id: validator_key_id(&pubkey),
        pubkey,
        weight,
        first,
        active,
    }
}

fn minimum(day: ffg::Weights, rules: &Rules) -> u64 {
    let (mut lo, mut hi) = (0, day.w);
    assert!(!ffg::justified(lo, day, rules) && ffg::justified(hi, day, rules));
    while hi - lo > 1 {
        let mid = lo + (hi - lo) / 2;
        if ffg::justified(mid, day, rules) {
            hi = mid;
        } else {
            lo = mid;
        }
    }
    assert!(hi <= day.x);
    hi
}

fn record(entries: &[RosterEntry], rules: &Rules) -> (Roster, ffg::Weights) {
    let mut accounts = BTreeMap::new();
    for e in entries {
        let (w, active, first) = accounts
            .entry(e.account)
            .or_insert((0u64, e.active, e.first));
        assert_eq!((*active, *first), (e.active, e.first));
        *w = w.checked_add(e.weight).unwrap();
    }
    // Exercise native account-level totals at one fixed synthetic instant.
    let fix_ms = u64::from(DAY - 1) * 86_400_000 + u64::from(rules.roster_fix_ms);
    let totals = roster::totals(
        accounts
            .values()
            .map(|&(w, active, first)| (w, if active { fix_ms } else { 0 }, first)),
        fix_ms,
        rules.active_window_ms,
    )
    .unwrap();
    let ffg::Weights { w, x, f } = totals;
    let top = roster::top_of(entries).unwrap();
    let keys = u32::try_from(entries.len()).unwrap();
    let root = roster::root(DAY, keys, &top, w, x, f);
    let r = Roster {
        roster_root: root,
        top,
        keys,
        accounts: accounts.len() as u32,
        w,
        x,
        f,
        flags: 0,
    };
    roster::verify_list(DAY, &r, entries).unwrap();
    assert!(roster::verify_list(DAY + 1, &r, entries).is_err());
    assert!(r.accounts < r.keys && r.f > 0 && r.x > 0 && r.f + r.x < r.w);
    (r, totals)
}

fn root_preimage(r: &Roster) -> Vec<u8> {
    let preimage = [
        tag("6529.ChainRosterRoot.v1"),
        uint_word(DAY.into()),
        uint_word(r.keys.into()),
        r.top,
        uint_word(r.w.into()),
        uint_word(r.x.into()),
        uint_word(r.f.into()),
    ]
    .concat();
    assert_eq!(keccak256(&preimage), r.roster_root);
    preimage
}

fn packed(entries: &[RosterEntry]) -> Vec<u8> {
    let mut out = Vec::with_capacity(entries.len() * 73);
    for e in entries {
        out.extend_from_slice(&e.key_id);
        out.extend_from_slice(&e.account);
        out.extend_from_slice(&e.weight.to_be_bytes());
        out.push(u8::from(e.first) | (u8::from(e.active) << 1));
    }
    out
}

fn position(i: usize, entries: &[RosterEntry], leaves: &[(B32, u64)], r: &Roster) -> Value {
    let mut width = 1;
    let mut siblings = Vec::new();
    let mut top = leaves[i];
    let mut before = 0;
    while width < entries.len() {
        let peer = (i / width) ^ 1;
        let start = peer * width;
        if start < entries.len() {
            let node = roster::sum_top(&leaves[start..(start + width).min(entries.len())]).unwrap();
            let left = start < i;
            if left {
                before += node.1;
            }
            let pair = if left { [node, top] } else { [top, node] };
            top = roster::sum_top(&pair).unwrap();
            siblings.push(json!({"level":width.trailing_zeros(),"left":left,"hash":hex(&node.0),"sum":node.1}));
        }
        width *= 2;
    }
    assert_eq!(top, (r.top, r.w));
    assert_eq!(before, entries[..i].iter().map(|e| e.weight).sum::<u64>());
    let entry = entries[i];
    json!({"index":i,"keyId":hex(&entry.key_id),"account":hex(&entry.account),"first":entry.first,
           "active":entry.active,"before":before,"weight":entry.weight,"endExclusive":before+entry.weight,
           "leaf":hex(&leaves[i].0),"siblings":siblings})
}

fn sample(source: &[RosterEntry], n: usize, rules: &Rules) -> Value {
    let mut entries = source[..n].to_vec();
    // A floor-limited case with two active slices from one account.
    if n == 7 {
        for item in &mut entries[4..] {
            item.active = false;
        }
    }
    entries.sort_unstable_by_key(|e| e.key_id);
    let (r, weights) = record(&entries, rules);
    let minimum_vote = minimum(weights, rules);
    if n == 7 {
        assert_eq!((r.w, r.x, r.f, minimum_vote), (14000, 4800, 2000, 4001));
    }
    let k = committees::per_slot(
        r.keys,
        rules.slots_per_epoch,
        rules.committee_cap,
        rules.max_committees_per_slot,
    );
    let first_slot = EPOCH * u64::from(rules.slots_per_epoch);
    assert_eq!(first_slot, 3208);
    let seed = committees::seed(&rules.network_id, EPOCH, &MIX);
    let draw = committees::EpochDraw {
        epoch: EPOCH,
        first_slot,
        day: DAY,
        slots_per_epoch: rules.slots_per_epoch,
        n: r.keys,
        k,
        seed,
    };
    let committees = draw.committees();
    let mut proposers = Vec::new();
    let mut selected = BTreeSet::from([0, n / 2, n - 1]);
    for flags in [(false, false), (false, true), (true, false)] {
        selected.insert(
            entries
                .iter()
                .position(|e| (e.first, e.active) == flags)
                .unwrap(),
        );
    }
    let mut assigned = BTreeSet::new();
    for (j, groups) in committees.iter().enumerate() {
        let slot = first_slot + j as u64;
        assert_eq!(groups.len(), k as usize);
        assert_eq!(draw.due(slot).unwrap(), groups.concat());
        for group in groups {
            assert!(group.len() <= rules.committee_cap as usize);
            for &index in group {
                assert!(assigned.insert(index));
            }
        }
        let hash = committees::proposer_hash(&rules.network_id, slot, &MIX);
        let ticket = committees::hash_mod(&hash, r.w);
        let (index, offset) = committees::walk(
            entries
                .iter()
                .enumerate()
                .map(|(i, e)| (i as u32, e.weight)),
            ticket,
        )
        .unwrap();
        let e = entries[index as usize];
        selected.insert(index as usize);
        proposers.push(
            json!({"slot":slot,"hash":hex(&hash),"draw":ticket,"index":index,"offset":offset,
            "before":ticket-offset,"weight":e.weight,"keyId":hex(&e.key_id)}),
        );
    }
    assert_eq!(assigned.len(), n);
    let leaves: Vec<_> = entries.iter().map(roster::leaf).collect();
    let positions: Vec<_> = selected
        .into_iter()
        .map(|i| position(i, &entries, &leaves, &r))
        .collect();
    json!({
        "day":DAY,"keys":r.keys,"accounts":r.accounts,"flags":r.flags,"w":r.w,"x":r.x,"f":r.f,
        "top":hex(&r.top),"root":hex(&r.roster_root),"rootPreimage":hex(&root_preimage(&r)),
        "minimumVote":minimum_vote,"packed":hex(&packed(&entries)),"positions":positions,
        "network":hex(&rules.network_id),"mix":hex(&MIX),"epoch":EPOCH,"firstSlot":first_slot,
        "slotMs":rules.slot_ms,"slotsPerEpoch":rules.slots_per_epoch,"seed":hex(&seed),"k":k,
        "committees":committees,"proposers":proposers
    })
}

fn main() {
    let rules = Rules::v1(keccak256(b"6529.RosterCostTest.network"));
    assert_eq!(
        (rules.slot_ms, rules.slots_per_epoch, rules.max_roster_keys),
        (30000, 8, 13796)
    );
    assert_eq!(
        (rules.committee_cap, rules.max_committees_per_slot),
        (200, 16)
    );
    assert_eq!(
        (
            rules.finality_num,
            rules.finality_den,
            rules.floor_num,
            rules.floor_den
        ),
        (2, 3, 1, 2)
    );
    let entries: Vec<_> = (0..*SIZES.last().unwrap()).map(fixture).collect();
    for n in SIZES {
        println!("{}", sample(&entries, n, &rules));
    }
}
