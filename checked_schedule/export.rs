//! Separate local R19 chain. No transfers, production credentials or listed lines.
mod common;
use blst::min_pk::{PublicKey, Signature};
use chain_block::testing::{rules, validator, verdict, Chain, N0, NID, T0};
use chain_block::{anchor, copy, frame, propose};
use chain_exec::consensus::roster;
use chain_exec::ratings::{ALL, NIC, REP};
use chain_exec::{
    consensus::{committees, ffg::Finality},
    typed,
};
use chain_state::{keys as state_keys, proof::StateProof};
use chain_tx::consensus::{
    self, AuthKey, Authorization, ChainCheckpoint, ChainVote, GenesisAccount, RosterFile, VoteItem,
};
use chain_tx::hash::keccak256;
use chain_tx::hash::{hex, B32, ZERO32};
use chain_tx::ops::{IdentityCreate, Op, RatingSet};
use chain_tx::rules::{Rules, DAY_MS};
use chain_tx::schedule::{
    decode_schedule_file, encode_schedule_file, rule_entry, rule_entry_with_import, schedule_root, with_eth_start,
    Entry, Schedule, TEST_ETH_START,
};
use keys::{
    bls::{aggregate, SecretKey},
    chain_signer::ChainSigner,
    digests,
};
use serde_json::{json, Value};
use std::{collections::BTreeMap, path::Path};

type Signers = BTreeMap<B32, ChainSigner>;

fn vote_json(item: &VoteItem, indices: &[u32]) -> Value {
    let v = item.vote;
    assert_eq!(item.counts, vec![1; indices.len()]);
    json!({"slot":v.slot,"head":hex(&v.head),"sourceEpoch":v.source.epoch,"sourceRoot":hex(&v.source.root),
        "targetEpoch":v.target.epoch,"targetRoot":hex(&v.target.root),"rosterRoot":hex(&v.roster_root),
        "encoded":hex(&item.encode().unwrap()),"digest":hex(&v.digest(&NID)),"keyIndices":indices,
        "uncompressed":hex(&Signature::from_bytes(&item.signature).unwrap().serialize())})
}

fn ids() -> Vec<u8> {
    chain_tx::identities::IdentitiesFile::default().encode()
}
fn schedule(active_window_ms: u64, lease_ms: u64) -> Schedule {
    let mut entries = vec![Entry::new(
        1,
        Rules { slot_ms: 3_600_000, vote_deadline_ms: 120_000, active_window_ms, lease_ms, ..rules() }.params(),
        0,
        T0,
    )];
    for version in 2..=19 {
        let prior = Schedule::new(entries.clone(), NID);
        let e = if version == 6 {
            rule_entry_with_import(&prior, version, Some(N0 + version - 1), chain_tx::hash::keccak256(&ids())).unwrap()
        } else if version == 19 {
            Entry::new(19, chain_tx::versions::row19_params(), 432, T0 + 18 * DAY_MS)
        } else {
            with_eth_start(rule_entry(&prior, version, Some(N0 + version - 1)).unwrap(), &TEST_ETH_START)
        };
        entries.push(e);
    }
    // The test-only profile must be selected explicitly, even with the same schedule bytes.
    let bytes = encode_schedule_file(&entries).unwrap();
    assert!(!Schedule::new(entries, NID).check().is_empty());
    let sched = Schedule::rule19_devnet(decode_schedule_file(&bytes).unwrap(), NID);
    assert!(sched.rules_at(432).unwrap().private_full_19());
    assert_eq!(sched.check(), Vec::<String>::new());
    sched
}

fn start(dir: &Path, sched: Schedule) -> (Chain, Signers, B32) {
    let mut signers = Signers::new();
    let mut accounts = Vec::new();
    let domain = consensus::registry_domain();
    for i in 0..6u8 {
        let w = validator(i);
        let sk = SecretKey::from_ikm(&[i + 1; 32]).unwrap();
        let key = AuthKey {
            pubkey: sk.public_key().to_bytes(),
            share: 1,
            pop: sk.sign_chain_pop(&NID, &keys::Address(w.address())).to_bytes(),
        };
        let mut auth = Authorization {
            wallet: w.address(),
            principal: ZERO32,
            auth_version: 1,
            ref_block_number: 0,
            ref_block_hash: ZERO32,
            machine_group: ZERO32,
            keys: vec![key],
            limited_key: None,
            wallet_signature: [0; 65],
        };
        auth.wallet_signature = w.sign(&auth.digest(&NID, &domain));
        accounts.push(GenesisAccount { auth, weight: 100 + 10 * u64::from(i) });
        let signer = ChainSigner::open(dir, sk, NID).unwrap();
        signers.insert(*signer.key_id(), signer);
    }
    accounts.sort_by_key(|a| a.auth.wallet);
    let file = RosterFile { version: consensus::ROSTER_AUTHORIZATIONS, tdh_day: N0 - 1, accounts }.encode().unwrap();
    let genesis = encode_schedule_file(&sched.entries()[..1]).unwrap();
    let files = anchor::GenesisFiles { reservations: None, roster: &file, schedule: &genesis };
    let mut a = anchor::build(&NID, &domain, &files, &common::KeysBls).unwrap();
    a.start.imports = chain_exec::import::verify_files(&sched, &[("identities", &ids())]).unwrap();
    assert!(a.start.imports.unfiled().is_empty());
    (Chain::anchored(sched, a), signers, files.root().unwrap())
}

fn finality(c: &Chain) -> Finality {
    typed::get(&c.state, &state_keys::finality()).unwrap()
}

fn vote_duties(c: &Chain) -> (ChainVote, digests::ChainVote, u16, Vec<B32>) {
    let slot = c.slot;
    let epoch = c.sched.epoch(slot).unwrap();
    let day = c.sched.cycle_day(slot).unwrap() as u32;
    let target = if slot % 2 == 0 {
        c.root
    } else {
        typed::get::<typed::Checkpoint, _>(&c.state, &state_keys::checkpoint(epoch)).unwrap().root
    };
    let vote = ChainVote {
        slot,
        head: c.root,
        source: finality(c).curr_justified,
        target: ChainCheckpoint { epoch, root: target },
        roster_root: c.roster_root(day),
    };
    let convert = |x: ChainCheckpoint| digests::ChainCheckpoint { epoch: x.epoch, root: x.root };
    let req = digests::ChainVote {
        slot,
        head: c.root,
        source: convert(vote.source),
        target: convert(vote.target),
        roster_root: vote.roster_root,
    };
    let lists = c.committed();
    let mut cx = c.cx(slot + 1, &lists);
    cx.bls = &common::KeysBls;
    let groups = committees::of_slot(&c.state, &cx, slot).unwrap();
    let roster = c.list(day);
    let mut mask = 0;
    let mut ids = vec![];
    for (i, members) in groups.members.iter().enumerate() {
        if !members.is_empty() {
            mask |= 1 << i;
            for index in members {
                ids.push(roster[*index as usize].key_id);
            }
        }
    }
    (vote, req, mask, ids)
}

fn vote_item(vote: ChainVote, mask: u16, sigs: &[keys::bls::Signature]) -> VoteItem {
    VoteItem {
        vote,
        committees: mask,
        counts: vec![1; sigs.len()],
        signature: aggregate(&sigs.iter().collect::<Vec<_>>()).unwrap().to_bytes(),
    }
}

fn vote(c: &Chain, signers: &Signers) -> VoteItem {
    let (vote, req, mask, ids) = vote_duties(c);
    let sigs: Vec<_> = ids.iter().map(|id| signers[id].sign_vote(&req).unwrap()).collect();
    vote_item(vote, mask, &sigs)
}

fn tx(n: u8, principal: B32, op: Op, slot: u64, nonce: u64) -> Vec<u8> {
    use chain_tx::{envelope::SignedTx, header::TxHeader};
    let wallet = validator(n);
    let at = T0 + slot * 3_600_000;
    let header = TxHeader {
        rule_version: 19,
        nonce,
        principal,
        key_type: 1,
        key_id: wallet.key_id(),
        not_before: at,
        expires_at: at + 60_000,
        fee_mode: 3,
        max_fee: 10_000_000_000_000_000_000,
        max_work: 3_000_000,
        tip_per_ru: 1_000_000_000,
        ..TxHeader::default()
    };
    let mut t = SignedTx {
        network_id: NID,
        header,
        op_type: op.code(),
        op_version: op.version(),
        body: op.to_value(),
        signatures: vec![],
    };
    t.signatures.push(wallet.entry(&t.tx_id().unwrap()));
    t.encode().unwrap()
}

fn principal(c: &Chain, n: u8) -> B32 {
    typed::get::<typed::AddressBinding, _>(&c.state, &state_keys::address_binding(&validator(n).address()))
        .unwrap()
        .principal_id
}

fn transactions(c: &Chain, slot: u64) -> Vec<Vec<u8>> {
    if slot == 433 {
        let create =
            Op::IdentityCreate(IdentityCreate { legacy_id: [0; 16], handle: String::new(), profile_doc_cid: vec![] });
        return (0..2).map(|i| tx(i, ZERO32, create.clone(), slot, 0)).collect();
    }
    // prior_version references the height of the last update of the same rating.
    let (nonce, matter, value, prior_version) = match slot {
        434 => (0, NIC, 31, 0),
        435 => (1, REP, 17, 0),
        457 => (2, NIC, 30, 10),
        _ => return vec![],
    };
    let (category, category_name) =
        if matter == REP { (chain_tx::ids::category_id("Offline"), "Offline".into()) } else { (ZERO32, String::new()) };
    let op = Op::RatingSet(RatingSet {
        matter,
        target_kind: 1,
        target: principal(c, 0),
        category,
        category_name,
        value,
        prior_version,
    });
    vec![tx(1, principal(c, 1), op, slot, nonce)]
}

type BeforeBlock = fn(&Chain, &Signers, u64, &mut propose::Contents);
type AfterBlock = fn(&Chain, &Signers, u64, &mut Value);

fn step(
    c: &mut Chain,
    signers: &Signers,
    slot: u64,
    before: impl FnOnce(&Chain, &Signers, u64, &mut propose::Contents),
) -> Value {
    produce_step(c, signers, slot, None, None, before)
}

// The stream supplies its own updates after the common bootstrap. Only the
// fixed histories use the scheduled rating change and the six omitted votes.
fn produce_step(
    c: &mut Chain,
    signers: &Signers,
    slot: u64,
    stream_nic: Option<i64>,
    peer_votes: Option<VoteItem>,
    before: impl FnOnce(&Chain, &Signers, u64, &mut propose::Contents),
) -> Value {
    let txs = if stream_nic.is_some() && slot > 435 { Vec::new() } else { transactions(c, slot) };
    let mut body = propose::Contents { txs, ..Default::default() };
    if matches!(slot, 2 | 30 | 54 | 78) {
        let wallets = (0..6).map(|i| validator(i).address()).collect::<Vec<_>>();
        let d = chain_block::testing::tdh_day_with(
            c,
            N0 + (slot / 24) as u32,
            chain_block::testing::tdh_lists_of(&wallets, 90_000),
        );
        body.system.push(d.system_item());
    }
    if slot >= 432 {
        before(c, signers, slot, &mut body);
        // Only SYSTEM and TXS may vary. The exporter supplies VOTES below.
        assert!(body.auth.is_empty() && body.faults.is_empty() && body.votes.is_empty());
    }
    // testing::Chain holds the lists and parent. All block execution and aggregate
    // signature checks use the validator's real KeysBls adapter.
    let inputs = frame::Inputs { bls: &common::KeysBls, ..c.inputs() };
    let parent = c.parent();
    let step = frame::slot_step(&parent, slot, &inputs).unwrap();
    let signer = &signers[&step.proposer().key_id];
    let reveal = signer.sign_randao(c.sched.epoch(slot).unwrap()).unwrap().to_bytes();
    if c.slot > 0 && slot == c.slot + 1 && (stream_nic.is_some() || !(467..=472).contains(&slot)) {
        body.votes.push(peer_votes.unwrap_or_else(|| vote(c, signers)));
    }
    let draft = propose::assemble(&parent, step, reveal, &body, &inputs).unwrap().unwrap();
    let root = draft.root();
    let sig = signer.sign_proposal(slot, &root).unwrap().to_bytes();
    let (block, _) = draft.seal(sig);
    let raw = block.encode();
    let m = copy::match_bytes(&raw, &NID, &c.sched, &common::KeysBls).unwrap();
    let a = *verdict(frame::apply_block(&parent, &m, slot, &inputs).unwrap());
    assert_eq!(a.results.len(), body.txs.len());
    assert_eq!(a.commitment.rule_schedule_root, schedule_root(c.sched.activated(slot)));
    assert_eq!(a.commitment.outbox_root, chain_tx::outbox::root_of(&a.beside.outbox));
    for r in &a.results {
        assert_eq!(r.code, 0);
    }
    c.state.commit(a.prepared).unwrap();
    c.lists.keep(&a.fixes);
    c.root = root;
    c.slot = slot;
    c.height += 1;
    c.beside = a.beside;

    let f = finality(c);
    let context = &block.body.sections[0].items[0];
    let leaf = chain_exec::end::history_leaf(
        c.height,
        a.commitment.native_time,
        &keccak256(context),
        &m.body_roots().txs_root(),
        body.txs.len() as u32,
    );
    if slot < 432 {
        assert_eq!(a.commitment.outbox_root, ZERO32);
        return json!({"slot":slot,"height":c.height,"root":hex(&root),"raw":hex(&raw),"leaf":hex(&leaf)});
    }
    let indices: Vec<_> = a.votes.first.iter().map(|v| v.index).collect();
    let votes: Vec<_> = body.votes.iter().map(|v| vote_json(v, &indices)).collect();
    let counts: Vec<_>=a.votes.ffg.iter().map(|cnt|{
        let v=body.votes[0].vote;
        let first = a.votes.first.iter().find(|first|first.key_id==cnt.key_id).unwrap();
        json!({"keyIndex":first.index,"weight":cnt.weight,"voteEpoch":v.target.epoch,"sourceRoot":hex(&v.source.root),"sourceEpoch":v.source.epoch})
    }).collect();
    let txs:Vec<_>=body.txs.iter().zip(a.results.iter()).map(|(bytes,r)|{
        let tx=chain_tx::envelope::SignedTx::decode_admitted(bytes,c.sched.rules_at(slot).unwrap()).unwrap();
        assert_eq!(tx.tx_id().unwrap(),r.tx_id);
        json!({"id":hex(&r.tx_id),"encoded":hex(bytes),"signatures":hex(&tx.signatures_ce()),"code":r.code,"detail":r.detail,"feePaid":r.fee_paid,"ruUsed":r.ru_used})
    }).collect();
    let mut proofs = json!({});
    let snapshot_nic = match stream_nic {
        Some(value) if slot >= 436 && slot % 2 == 0 => Some(value),
        None if slot == 456 => Some(31),
        None if slot == 458 => Some(30),
        _ => None,
    };
    if let Some(expected) = snapshot_nic {
        let id = principal(c, 0);
        let nic = state_keys::rating_total(1, &id, NIC, &ZERO32);
        let rep = state_keys::rating_total(1, &id, REP, &ALL);
        let n = typed::get::<typed::RatingTotal, _>(&c.state, &nic).unwrap();
        let r = typed::get::<typed::RatingTotal, _>(&c.state, &rep).unwrap();
        assert_eq!((n.sum, n.raters, r.sum, r.raters), (i128::from(expected), 1, 17, 1));
        let fields = c.beside.finalized_commitment(&c.state, &c.sched, c.slot, c.height).unwrap();
        assert_eq!(fields, a.commitment);
        for (name, key) in [
            ("binding", state_keys::address_binding(&validator(0).address())),
            ("bindingB", state_keys::address_binding(&validator(1).address())),
            ("principal", state_keys::principal(&id)),
            ("principalB", state_keys::principal(&principal(c, 1))),
            ("nic", nic),
            ("rep", rep),
            ("absent", state_keys::address_binding(&[0x77; 20])),
            ("finality", state_keys::finality()),
            ("meta", state_keys::meta()),
            ("tdhDay", state_keys::tdh_day(N0 + 3)),
        ] {
            let p = StateProof {
                header_version: 1,
                header_fields_hash: block.header.fields_hash(),
                fields: fields.clone(),
                proof: c.state.prove(&key).unwrap(),
            };
            assert_eq!(p.proof.value.is_none(), name == "absent");
            let bytes = p.encode();
            let decoded = StateProof::decode(&bytes).unwrap();
            decoded.verify(&root).unwrap();
            assert!(decoded.verify(&block.header.parent_root).is_err());
            proofs[name] = json!(hex(&bytes));
        }
    }

    let mut row = json!({
        "slot":slot,"height":c.height,"root":hex(&root),"header":hex(&block.header.encode()),"context":hex(context),
        "state":hex(&a.commitment.words().concat()),"proofs":proofs,
        "randaoUncompressed":hex(&Signature::from_bytes(&reveal).unwrap().serialize()),
        "proposalUncompressed":hex(&Signature::from_bytes(&sig).unwrap().serialize()),
        "auth":[],"txs":txs,"txCount":txs.len(),"votes":votes,"voteCount":votes.len(),"counts":counts,"countLen":counts.len(),
        "finalizedEpoch":f.finalized.epoch,"finalizedRoot":hex(&f.finalized.root),"justifiedEpoch":f.curr_justified.epoch,"justifiedRoot":hex(&f.curr_justified.root),
        "bits":f.bits,"prevTargetWeight":f.prev_target_weight,"currTargetWeight":f.curr_target_weight
    });
    if !body.system.is_empty() {
        row["system"] = json!(body.system.iter().map(|item| hex(item)).collect::<Vec<_>>());
    }
    if stream_nic.is_some() {
        row["raw"] = json!(hex(&raw));
    }
    row
}
fn roster_json(c: &Chain, day: u32) -> Value {
    let r = typed::get::<typed::Roster, _>(&c.state, &state_keys::roster(day)).unwrap();
    assert_eq!(r.flags, typed::Roster::KEPT);
    let list = c.list(day);
    roster::verify_list(day, &r, list).unwrap();
    let entries: Vec<_>=list.iter().map(|e|json!({
        "account":hex(&e.account),"active":e.active,"first":e.first,"keyId":hex(&e.key_id),
        "pubkey":hex(&e.pubkey),"weight":e.weight,"uncompressed":hex(&PublicKey::from_bytes(&e.pubkey).unwrap().serialize())
    })).collect();
    json!({"day":day,"root":hex(&r.roster_root),"top":hex(&r.top),"w":r.w,"x":r.x,"f":r.f,"entryCount":entries.len(),"entries":entries})
}
fn history(profile: &str, sched: Schedule) -> Value {
    history_with(
        profile,
        sched,
        |_, _, _, _| {},
        |c, _, _, _| {
            assert_eq!(chain_tx::outbox::root_of(&c.beside.outbox), ZERO32);
        },
    )
}

// A separate fixture may add proposal contents before signing and export
// observations after validation. Neither hook can mutate validator state.
fn history_with(profile: &str, sched: Schedule, before: BeforeBlock, after: AfterBlock) -> Value {
    history_until(profile, sched, before, after, 482)
}

fn history_until(profile: &str, sched: Schedule, before: BeforeBlock, after: AfterBlock, last_slot: u64) -> Value {
    history_with_state(profile, sched, before, after, last_slot).0
}

// Keep the validated chain for tests that continue after the last exported block.
fn history_with_state(
    profile: &str,
    sched: Schedule,
    before: BeforeBlock,
    after: AfterBlock,
    last_slot: u64,
) -> (Value, Chain, Signers) {
    assert!(sched.check().is_empty());
    let dir = std::path::PathBuf::from(std::env::var_os("CHECKED_SIGNER_DIR").unwrap()).join(profile);
    std::fs::create_dir(&dir).unwrap();
    let (mut c, signers, files) = start(&dir, sched);
    let genesis = c.root;
    let prelude: Vec<_> = [2, 3, 4, 30, 54, 78, 120].into_iter().map(|s| step(&mut c, &signers, s, before)).collect();
    let anchor = c.root;
    let mix = chain_state::randao::state(&c.state).unwrap().mix;
    let mut rosters = vec![];
    let mut blocks = vec![];
    for slot in 432..=last_slot {
        let mut b = step(&mut c, &signers, slot, before);
        after(&c, &signers, slot, &mut b);
        if slot % 24 == 0 {
            rosters.push(roster_json(&c, c.sched.cycle_day(slot).unwrap() as u32));
        }

        blocks.push(b);
    }
    let mut history = history_header(&c, files, genesis, &prelude, anchor, mix);
    history["blockCount"] = json!(blocks.len());
    history["blocks"] = Value::Array(blocks);
    history["rosterCount"] = json!(rosters.len());
    history["rosters"] = Value::Array(rosters);
    (history, c, signers)
}

fn history_header(c: &Chain, files: B32, genesis: B32, prelude: &[Value], anchor: B32, mix: B32) -> Value {
    let prefix: Vec<_> = prelude.iter().map(|b| &b["leaf"]).collect();
    let r = c.sched.rules_at(432).unwrap();
    let entries = c.sched.entries();
    let rows: Vec<_> = entries
        .iter()
        .map(|e| {
            json!({
                "version":e.rule_version,"slot":e.activation_slot,"startMs":e.activation_time_ms,
                "params":hex(&chain_tx::params::encode_params(&e.params)),"programIdsRoot":hex(&e.program_ids_root)
            })
        })
        .collect();
    let rules = json!({"rosterFixMs":r.roster_fix_ms,"committeeCap":r.committee_cap,"maxCommitteesPerSlot":r.max_committees_per_slot,
        "proposerWindowEpochs":r.proposer_window_epochs,"voteInclusionEpochs":r.vote_inclusion_epochs,"network":hex(&NID),"slotMs":r.slot_ms,"slotsPerEpoch":r.slots_per_epoch,
        "startMs":T0,"finalityNum":r.finality_num,"finalityDen":r.finality_den,
        "floorNum":r.floor_num,"floorDen":r.floor_den,"scheduleRoot":hex(&schedule_root(entries)),
        "schedule":rows,"testClockOnly":true,"scheduleFaults":c.sched.check()});
    json!({
        "wallets":(0..6).map(|i|hex(&validator(i).address())).collect::<Vec<_>>(),
        "wallet":hex(&validator(0).address()),"walletB":hex(&validator(1).address()),"absentWallet":hex(&[0x77;20]),
        "principal":hex(&principal(c,0)),"principalB":hex(&principal(c,1)),
        "genesisFilesRoot":hex(&files),"genesisRoot":hex(&genesis),"prelude":prelude,"historyPrefix":prefix,
        "anchorRoot":hex(&anchor),"anchorMix":hex(&mix),"firstSlot":432,"firstHeight":8,
        "rules":rules,"scheduleFile":hex(&encode_schedule_file(entries).unwrap()),
        "blocks":[],"blockCount":0,"rosters":[],"rosterCount":0,"outboxIds":[]
    })
}

#[test]
fn inactive_roster_cannot_finalize() {
    let h = history("inactive", schedule(DAY_MS, 7 * DAY_MS));
    assert_eq!(h["rules"]["scheduleRoot"], "0xb46968eca50eced17910ffd7ebcda82ea9f87eeb67e97b551965d66ee8ca01b3");
    for r in h["rosters"].as_array().unwrap() {
        assert_eq!(r["x"], 0);
    }
    for b in h["blocks"].as_array().unwrap() {
        assert_eq!(b["countLen"], 0);
        assert_eq!(b["finalizedEpoch"], 0);
    }
    assert_eq!(h["blocks"][1]["voteCount"], 1);
}

#[test]
fn checked() {
    let h = history("active", schedule(24 * DAY_MS, 30 * DAY_MS));
    assert_eq!(h["rules"]["scheduleRoot"], "0xd80d275e45245feee8f7241ed23fcc789f1d1a8c9e2bffb54df50e2357627436");
    for r in h["rosters"].as_array().unwrap() {
        assert_eq!(r["x"], 540000);
        assert_eq!(r["w"], r["x"]);
        assert_eq!(r["f"], 0);
    }
    let blocks = h["blocks"].as_array().unwrap();
    let at = |slot: usize| &blocks[slot - 432];
    for (slot, accepted) in [(432, 440), (456, 464), (458, 466), (472, 480)] {
        let root = &at(slot)["root"];
        assert_ne!(&at(accepted - 1)["finalizedRoot"], root);
        assert_eq!(&at(accepted)["finalizedRoot"], root);
        assert_eq!(at(accepted)["finalizedEpoch"], slot / 2);
    }
    for slot in 468..=479 {
        assert_eq!(at(slot)["finalizedRoot"], at(460)["root"]);
    }
    let path = std::env::var_os("CHECKED_FFG_OUTPUT").unwrap();
    std::fs::write(path, format!("{}\n", serde_json::to_string_pretty(&h).unwrap())).unwrap();
}
