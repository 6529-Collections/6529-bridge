//! Synthetic post-state inputs shared by the identity and checkpoint fixtures.
//! Exercise native record updates without simulating transaction admission.
use chain_exec::bindings;
use chain_exec::ratings::{lists, RatingKey, ALL, NIC, REP};
use chain_exec::tdh::HeldLists;
use chain_exec::typed::{self, AddressBinding, Principal};
use chain_state::{keys, State};
use chain_tx::hash::{B32, ZERO32};
use chain_tx::ids::asset_fake6529;

const A: [u8; 20] = [0x11; 20];
const B: [u8; 20] = [0x22; 20];
const C: [u8; 20] = [0x33; 20];
const D: [u8; 20] = [0x44; 20];
pub const P: B32 = [0xaa; 32];
pub const Q: B32 = [0xbb; 32];
const CATEGORY: B32 = [0xcc; 32];

/// Apply once per step, in order. The returned keys include absences.
pub fn seed(state: &mut State, height: u64, now_ms: u64) -> Vec<(&'static str, Vec<u8>)> {
    let nic = RatingKey { target_kind: 1, target: P, rater: Q, matter: NIC, category: ZERO32 };
    let currency = asset_fake6529();
    match height {
        4 => {
            for (id, anchor, cid) in [(P, A, [0xc1; 32]), (Q, C, [0xc2; 32])] {
                let principal = Principal {
                    kind: Principal::PERSON,
                    status: Principal::ACTIVE,
                    created_height: height,
                    anchor,
                    ..Principal::default()
                };
                typed::put(state, &keys::principal(&id), &principal).unwrap();
                bindings::bind(state, &id, &anchor, AddressBinding::ANCHOR, cid, 1, height, &currency).unwrap();
            }
            bindings::bind(state, &P, &B, AddressBinding::CLUSTER, [0xc1; 32], 1, height, &currency).unwrap();

            lists::set(state, &nic, 100, height, &ZERO32).unwrap();
            // One rater, two categories. ALL counts both ratings.
            for (category, value) in [(CATEGORY, 125), ([0xdd; 32], 75)] {
                let rep = RatingKey { matter: REP, category, ..nic };
                lists::set(state, &rep, value, height, &ZERO32).unwrap();
            }
            // A present zero differs from Q's absent REP.
            for (rater, value) in [(P, 7), ([0xee; 32], -7)] {
                let key = RatingKey { target: Q, rater, ..nic };
                lists::set(state, &key, value, height, &ZERO32).unwrap();
            }
        }
        6 => assert_eq!(lists::set(state, &nic, -1, height, &ZERO32).unwrap(), 100),
        8 => {
            bindings::unbind(state, &P, &B, now_ms, &HeldLists::new()).unwrap();
        }
        10 => {
            bindings::bind(state, &Q, &B, AddressBinding::CLUSTER, [0xc2; 32], 2, height, &currency).unwrap();
        }
        _ => panic!("unexpected identity step {height}"),
    }
    vec![
        ("bindingA", keys::address_binding(&A)),
        ("bindingB", keys::address_binding(&B)),
        ("bindingC", keys::address_binding(&C)),
        ("bindingD", keys::address_binding(&D)),
        ("principalA", keys::principal(&P)),
        ("principalB", keys::principal(&Q)),
        ("nicA", keys::rating_total(1, &P, NIC, &ZERO32)),
        ("nicB", keys::rating_total(1, &Q, NIC, &ZERO32)),
        ("repA", keys::rating_total(1, &P, REP, &ALL)),
        ("repB", keys::rating_total(1, &Q, REP, &ALL)),
        ("categoryA", keys::rating_total(1, &P, REP, &CATEGORY)),
    ]
}
