//! Offline integration test for the pinned validator's chain-exec crate.
mod common;
mod r19_identity_state;
mod r19_openings {
    use chain_exec::{
        bridge,
        bridge_seed::{counter_hash, entry, log, set_head, ALICE, BOB, CALLDATA},
        outbox,
        typed::{self, EthLine},
    };
    use chain_state::{keys, State};
    use chain_tx::{
        bridge as b,
        eth_lines::{EthEvent, EventKind},
        hash::{address_word as addr, hex, keccak256, list_top, tag, uint_word as word, B32},
        outbox as ob,
    };
    use serde_json::{json, Value as Json};

    include!("common/r19_opening.rs");
    // Delivery occurs on a copy only. This branch supplies Ethereum logs
    // directly to the validator's handler, without claiming inclusion.
    pub(super) fn returns(s: &State, height: u64) -> Json {
        let mut fork = s.fork();
        let mut events = json!({});
        consume(&mut fork, &mut events, height + 1, 0, "mint");
        consume(&mut fork, &mut events, height + 2, 1, "withdraw");
        assert!(bridge::equations(&fork).unwrap().is_empty());
        json!([events["mint"], events["withdraw"]])
    }

    pub(super) fn all(s: &State, ids: &[B32]) -> Json {
        Json::Array((0..ids.len()).map(|i| proof(s, ids, i)).collect())
    }
}
#[path = "common/world.rs"]
mod world;

// Compile the validator's own block codecs and commitment builder unchanged.
#[allow(dead_code, unused_imports)]
#[path = "../../chain-block/src/codec.rs"]
mod codec;
#[path = "../../chain-block/src/frame/commit.rs"]
mod commit;
#[allow(dead_code, unused_imports)]
#[path = "../../chain-block/src/roots.rs"]
mod roots;

use blst::min_pk::{PublicKey, Signature};
use chain_exec::consensus::{randao, roster};
use chain_exec::{bridge, bridge_seed, end, fees, outbox, Block};
use chain_state::{proof::StateProof, State};
use chain_tx::consensus::VoteItem;
use chain_tx::hash::{hex, keccak256, B32};
use chain_tx::rules::Rules;
use chain_tx::schedule::{schedule_root, Entry, Schedule};
use codec::{BlockBody, BlockContext, ResourceUse, Section, SignedBlockHeader};
use serde_json::{json, Value};
use world::{hour_rules, test_keys, Fork, World, T0};

const NET: B32 = [7; 32];

fn fixture() -> Fork {
    let clock = hour_rules(NET);
    let mut w = World::new(&clock, test_keys());
    let mut rules = Rules::rule19_devnet(NET);
    rules.slot_ms = clock.slot_ms;
    rules.slots_per_epoch = clock.slots_per_epoch;
    rules.committee_cap = clock.committee_cap;
    rules.max_committees_per_slot = clock.max_committees_per_slot;
    rules.max_roster_keys = clock.max_roster_keys;
    rules.roster_fix_ms = 36_000_000;
    // Obtain the same local line settings used when executing the handlers.
    bridge_seed::seed(
        &mut State::new(),
        &Block {
            height: 2,
            time_ms: T0 + 7_200_000,
        },
        &mut rules,
    );
    // This is a test-clock mapping, with the earlier vesting parameters
    // needed by daily settlement. It cannot be installed as a release.
    let entries = vec![
        Entry::new(1, Rules::v1(NET).params(), 0, T0),
        Entry::new(19, rules.params(), 0, T0),
    ];
    let sched = Schedule::rule19_devnet(entries, NET).map_rule_sets(|r| {
        if r.version == 1 {
            r.clone()
        } else {
            rules.clone()
        }
    });
    assert_eq!(sched.rules_at(0), Some(&rules));
    w.sched = sched.into();
    let labels = ["a", "b", "c", "d", "e", "f"];
    let accounts: Vec<_> = labels
        .iter()
        .enumerate()
        .map(|(i, &name)| (name, vec![(i, 1)], 100 + 10 * i as u64))
        .collect();
    w.anchor(&accounts);
    Fork::new(w, "bridge")
}

fn rosters(f: &Fork) -> Vec<Value> {
    f.fixed
        .iter()
        .map(|(&day, r)| {
            let list = &f.w.rosters.0[&day];
            roster::verify_list(day, r, list).unwrap();
            let entries: Vec<_> = list
                .iter()
                .map(|e| {
                    json!({
                        "account":hex(&e.account),"active":e.active,"first":e.first,
                        "keyId":hex(&e.key_id),"pubkey":hex(&e.pubkey),"weight":e.weight,
                        "uncompressed":hex(&PublicKey::from_bytes(&e.pubkey).unwrap().serialize())
                    })
                })
                .collect();
            json!({"day":day,"root":hex(&r.roster_root),"top":hex(&r.top),
           "w":r.w,"x":r.x,"f":r.f,"entryCount":entries.len(),"entries":entries})
        })
        .collect()
}

fn vote(item: &VoteItem, indices: &[u32]) -> Value {
    let v = item.vote;
    assert_eq!(item.counts, vec![1; indices.len()]);
    json!({"slot":v.slot,"head":hex(&v.head),"sourceEpoch":v.source.epoch,"sourceRoot":hex(&v.source.root),
        "targetEpoch":v.target.epoch,"targetRoot":hex(&v.target.root),"rosterRoot":hex(&v.roster_root),
        "encoded":hex(&item.encode().unwrap()),"digest":hex(&v.digest(&NET)),"keyIndices":indices,
        "uncompressed":hex(&Signature::from_bytes(&item.signature).unwrap().serialize())})
}

fn asset_proofs(w: &World, fields: &chain_state::StateCommitment, header: &SignedBlockHeader) -> Value {
    use chain_state::keys;
    use chain_tx::bridge::line_id;
    use chain_tx::hash::address_word;
    let prove = |key: Vec<u8>| {
        let proof = StateProof {
            header_version: 1,
            header_fields_hash: header.fields_hash(),
            fields: fields.clone(),
            proof: w.s.prove(&key).unwrap(),
        };
        proof.verify(&header.block_root()).unwrap();
        hex(&proof.encode())
    };
    let admission = |i: u16| {
        let number = i + 2;
        let contract = address_word(&[number as u8; 20]);
        json!({
            "lineNumber":number, "lineId":hex(&line_id(i)),
            "contractProof":prove(keys::bridge_contract(&contract)),
            "lineProof":prove(keys::bridge_line(&line_id(i))),
            "ethLineProof":prove(keys::eth_line(number)),
            "registerProof":prove(keys::eth_line(1))
        })
    };
    assert!(bridge::equations(&w.s).unwrap().is_empty());
    let balance = |i, expected| {
        let id = line_id(i);
        let line = bridge::line(&w.s, &id).unwrap().unwrap();
        assert_eq!(bridge::lock_of(&w.s, &id, &line).unwrap(), expected);
        prove(keys::balance(bridge::LOCK, &id, &line.asset_id))
    };
    json!({
        "root":hex(&header.block_root()),"height":fields.height,"timeMs":fields.native_time,
        "gateway":admission(1),"escrow":admission(2),
        "lockProof":balance(1,100),"holdProof":balance(2,15),
        "transfer1":prove(keys::bridge_transfer(1)), "transfer2":prove(keys::bridge_transfer(2)),
        "openRegister":prove(keys::eth_line(2)),
        "entryProofs":(0..4).map(|i|prove(keys::outbox_entry(i))).collect::<Vec<_>>()
    })
}

fn run(
    f: &mut Fork,
    beside: &mut commit::Beside,
    slot: u64,
    ids: &mut Vec<B32>,
    assets: &mut Value,
) -> Value {
    let items = if (17..=22).contains(&slot) {
        vec![]
    } else {
        f.items(slot, None)
    };
    let w = &mut f.w;
    let parent_root = w.head.1;
    let epoch = w.epoch(slot);
    let time_ms = w.sched.slot_start_ms(slot).unwrap();
    let rules = w.rules_at(slot);
    let fee_rules = world::fee_rules_of(&rules);
    let resources = fees::base_fees_of(&w.s, &fee_rules)
        .unwrap()
        .into_iter()
        .map(|(resource, base_fee)| ResourceUse {
            resource,
            base_fee,
            used: 0,
        })
        .collect();
    let mut proof_keys = vec![];
    let auth = if slot == 9 {
        vec![w.auth("a", &[], [0; 32], 2)]
    } else {
        vec![]
    };
    let mut b = w.block_with(slot, &items, &auth, &[], "bridge", &mut |w, _, _| {
        if slot == 2 {
            let mut r = rules.clone();
            *ids = bridge_seed::seed(
                &mut w.s,
                &Block {
                    height: slot,
                    time_ms,
                },
                &mut r,
            );
            assert_eq!(r, rules);
        }
        if matches!(slot, 4 | 6 | 8 | 10) {
            proof_keys = r19_identity_state::seed(&mut w.s, slot, time_ms);
        }
    });
    for x in &b.fixes {
        f.fixed.insert(x.day, x.record.clone());
    }
    let proposer_key_id = b.proposer.key_id;
    let key = &w.keys[w.tk(&proposer_key_id)];
    let context = BlockContext {
        slot,
        time_ms,
        epoch,
        cycle_day: w.day(slot),
        rule_version: rules.version,
        parent_root,
        proposer_key_id,
        randao_mix: chain_state::randao::state(&w.s).unwrap().mix,
    }
    .encode();
    let mut body = BlockBody {
        sections: vec![Section {
            id: codec::SEC_CONTEXT,
            items: vec![context.to_vec()],
        }],
    };
    if !items.is_empty() {
        body.sections.push(Section {
            id: codec::SEC_VOTES,
            items: items.iter().map(|v| v.encode().unwrap()).collect(),
        });
    }
    let auth_items: Vec<_> = auth
        .iter()
        .map(|a| chain_tx::consensus::encode_auth_item(a).unwrap())
        .collect();
    if !auth_items.is_empty() {
        body.sections.push(Section {
            id: codec::SEC_AUTH,
            items: auth_items.clone(),
        });
    }
    let roots = roots::body_roots(&body, |_, _| Err(())).unwrap();
    beside.history.push(end::history_leaf(
        b.height,
        time_ms,
        &keccak256(&context),
        &roots.txs_root(),
        0,
    ));
    outbox::catch_up(&w.s, &mut beside.outbox).unwrap();
    let fields = beside
        .finalized_commitment(&w.s, &w.sched, slot, b.height)
        .unwrap();
    assert_eq!(fields.outbox_root, chain_tx::outbox::outbox_root(ids));
    let mut header = SignedBlockHeader {
        network_id: NET,
        rule_version: rules.version,
        slot,
        height: b.height,
        parent_root,
        proposer_key_id,
        randao_reveal: key.sign(&randao::digest(&NET, epoch)).compress(),
        state_commitment: fields.hash(),
        body_root: roots.body_root,
        results_root: roots::results_root(&[]),
        body_bytes: body.encoded_len() as u32,
        body_encoding: 1,
        resources,
        signature: [0; 96],
    };
    let sig = key.sign(&header.proposal_digest(&NET));
    header.signature = sig.compress();
    // The upstream World normally uses labels. Replace its head before
    // generating any subsequent vote or checkpoint.
    b.root = header.block_root();
    w.head.1 = b.root;
    if slot == 2 || slot == 4 {
        assets[format!("h{slot}")] = asset_proofs(w, &fields, &header);
        if slot == 2 {
            assets["entries"] = r19_openings::all(&w.s, ids);
        } else {
            assets["returns"] = r19_openings::returns(&w.s, slot);
        }
    }
    let mut identity = json!({});
    if slot == 22 {
        use chain_exec::ratings::{ALL, REP};
        use chain_state::keys;
        let p = r19_identity_state::P;
        proof_keys = vec![
            ("bindingA", keys::address_binding(&[0x11; 20])),
            ("principalA", keys::principal(&p)),
            ("repA", keys::rating_total(1, &p, REP, &ALL)),
        ];
    }
    for (label, state_key) in proof_keys {
        let p = StateProof {
            header_version: 1,
            header_fields_hash: header.fields_hash(),
            fields: fields.clone(),
            proof: w.s.prove(&state_key).unwrap(),
        };
        p.verify(&b.root).unwrap();
        identity[label] = json!(hex(&p.encode()));
    }
    assert!(items.len() <= 1);
    let indices: Vec<_> = b.first.iter().map(|v| v.index).collect();
    let votes: Vec<_> = items.iter().map(|v| vote(v, &indices)).collect();
    assert_eq!(indices.len(), b.ffg.len());
    let counts: Vec<_> = b
        .ffg
        .iter()
        .zip(&b.first)
        .map(|(c, first)| {
            assert_eq!(c.key_id, first.key_id);
            let v = items[0].vote;
            json!({"voteEpoch":v.target.epoch,"sourceEpoch":v.source.epoch,
            "sourceRoot":hex(&v.source.root),"weight":c.weight,"keyIndex":first.index})
        })
        .collect();
    let fin = b.finality;
    let row = json!({
        "height":b.height,"slot":slot,"root":hex(&b.root),"header":hex(&header.encode()),
        "auth":auth_items.iter().map(|a|hex(a)).collect::<Vec<_>>(),"context":hex(&context),"randaoUncompressed":hex(&Signature::from_bytes(&header.randao_reveal).unwrap().serialize()),
        "proposalUncompressed":hex(&sig.serialize()),
        "state":hex(&fields.words().concat()),"identity":identity,"votes":votes,"voteCount":votes.len(),
        "counts":counts,"countLen":counts.len(),"finalizedEpoch":fin.finalized.epoch,
        "finalizedRoot":hex(&fin.finalized.root),"justifiedEpoch":fin.curr_justified.epoch,
        "justifiedRoot":hex(&fin.curr_justified.root),"bits":fin.bits,
        "prevTargetWeight":fin.prev_target_weight,"currTargetWeight":fin.curr_target_weight
    });
    f.blocks.insert(slot, b);
    row
}

#[test]
fn export() {
    let mut f = fixture();
    let anchor = f.w.head.1;
    let mix = chain_state::randao::state(&f.w.s).unwrap().mix;
    let mut ids = vec![];
    let mut beside = commit::Beside::new();
    let mut assets = json!({"networkId":hex(&NET),"destinationChainId":31337,"testOnlyLineAdmission":true,"assumedNetworkApproval":true});
    let blocks: Vec<_> = (1..=34)
        .map(|s| run(&mut f, &mut beside, s, &mut ids, &mut assets))
        .collect();
    let lists = rosters(&f);
    let r = f.w.rules_at(0);
    let entries = f.w.sched.entries();
    let schedule: Vec<_> = entries
        .iter()
        .map(|e| {
            json!({"version":e.rule_version,
        "params":hex(&chain_tx::params::encode_params(&e.params))})
        })
        .collect();
    let evidence = json!({
        "anchorMix":hex(&mix),"anchorRoot":hex(&anchor),"blocks":blocks,"blockCount":blocks.len(),
        "outboxIds":ids.iter().map(|i|hex(i)).collect::<Vec<_>>(),
        "rosters":lists,"rosterCount":lists.len(),
        "rules":{"rosterFixMs":r.roster_fix_ms,"committeeCap":r.committee_cap,"maxCommitteesPerSlot":r.max_committees_per_slot,
        "proposerWindowEpochs":r.proposer_window_epochs,"voteInclusionEpochs":r.vote_inclusion_epochs,"network":hex(&NET),"slotMs":r.slot_ms,"slotsPerEpoch":r.slots_per_epoch,
        "startMs":T0,"finalityNum":r.finality_num,"finalityDen":r.finality_den,
        "floorNum":r.floor_num,"floorDen":r.floor_den,"scheduleRoot":hex(&schedule_root(entries)),
        "schedule":schedule,"testClockOnly":true,"scheduleFaults":f.w.sched.check()}
    });
    assets["outboxIds"] = evidence["outboxIds"].clone();
    let path = std::path::PathBuf::from(std::env::var("FFG_OUTPUT").unwrap());
    std::fs::write(
        path.with_file_name("assets.json"),
        format!("{}\n", serde_json::to_string_pretty(&assets).unwrap()),
    )
    .unwrap();
    std::fs::write(
        path,
        format!("{}\n", serde_json::to_string_pretty(&evidence).unwrap()),
    )
    .unwrap();
}
