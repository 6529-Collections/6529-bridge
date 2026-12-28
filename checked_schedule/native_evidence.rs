//! Offline evidence for the bridge's fixed 18-version synthetic profile.
//! The native engine checks block execution, proposer eligibility and votes.
//! The Ethereum reader must validate evidence against its own bootstrap pin.
mod native_history;

use blst::min_pk::{PublicKey, Signature};
use chain_block::{
    codec::{Block, BlockContext, SEC_CONTEXT, SEC_TXS, SEC_VOTES},
    copy, roots,
};
use chain_exec::consensus::{
    committees,
    ffg::{self, Finality},
    roster::{self, Fixed},
    RosterEntry,
};
use chain_node::{bls::KeysBls, engine::tree::Held, genesis::Genesis};
use chain_tx::{
    consensus::VoteItem,
    envelope::SignedTx,
    hash::{hex, keccak256, Abi},
    rules::DAY_MS,
    schedule::schedule_root,
};
use native_history::{Driver, Result};
use serde_json::{json, Value};
use std::{
    collections::BTreeMap,
    env, fs,
    path::{Path, PathBuf},
};

fn g2(b: &[u8; 96]) -> Result<String> {
    let sig = Signature::sig_validate(b, true).map_err(|e| format!("invalid G2: {e:?}"))?;
    if sig.compress() != *b {
        return Err("noncanonical G2".into());
    }
    Ok(hex(&sig.serialize()))
}

fn entry(r: &RosterEntry) -> Result<Value> {
    let pk = PublicKey::key_validate(&r.pubkey).map_err(|e| format!("invalid G1: {e:?}"))?;
    if pk.compress() != r.pubkey {
        return Err("noncanonical G1".into());
    }
    Ok(json!({"account":hex(&r.account),"keyId":hex(&r.key_id),"pubkey":hex(&r.pubkey),
        "uncompressed":hex(&pk.serialize()),"active":r.active,"first":r.first,"weight":r.weight}))
}

#[derive(Default)]
pub(crate) struct Export {
    rosters: BTreeMap<u32, Fixed>,
    roster_heights: BTreeMap<u32, u64>,
    draws: BTreeMap<u64, committees::EpochDraw>,
    pub(crate) rows: Vec<(u64, Vec<u8>)>,
    pub(crate) anchor: Value,
}

impl Export {
    pub(crate) fn new(g: &Genesis) -> Result<Self> {
        let a = &g.anchor;
        let mut e = Self {
            anchor: json!({"root":hex(&a.root),"network":hex(g.network_id()),
            "header":hex(&a.header.encode()),"state":hex(&a.commitment.words().concat()),
            "randaoMix":hex(&a.mix),"genesisFilesRoot":hex(&a.genesis_files_root)}),
            ..Default::default()
        };
        e.add_roster(&a.roster)?;
        Ok(e)
    }
    fn add_roster(&mut self, r: &Fixed) -> Result<()> {
        roster::verify_list(r.day, &r.record, &r.entries)?;
        if self.rosters.insert(r.day, r.clone()).is_some() {
            return Err("duplicate roster".into());
        }
        Ok(())
    }
    fn votes(&self, g: &Genesis, b: &Block, held: &Held) -> Result<Vec<Value>> {
        let raw = b.body.section(SEC_VOTES).map(|s| s.items.as_slice()).unwrap_or_default();
        let ran = &held.applied.votes.items;
        if raw.len() != ran.len() {
            return Err("vote result length".into());
        }
        let mut items = Vec::new();
        for (bytes, item) in raw.iter().zip(ran) {
            let it = VoteItem::decode(bytes).map_err(|e| format!("vote decode {e:?}"))?;
            let v = it.vote;
            if v != item.vote || it.encode().map_err(|e| format!("vote encode {e:?}"))? != *bytes {
                return Err("inconsistent native vote".into());
            }
            let day = u32::try_from(g.schedule.cycle_day(v.slot).ok_or("vote outside schedule")?)?;
            let r = self.rosters.get(&day).ok_or("vote roster")?;
            if r.record.roster_root != v.roster_root {
                return Err("wrong roster".into());
            }
            let draw =
                self.draws.get(&v.target.epoch).ok_or_else(|| format!("missing epoch draw {}", v.target.epoch))?;
            let k = usize::try_from(v.slot.checked_sub(draw.first_slot).ok_or("early vote")?)?;
            let all = draw.committees();
            let indices: Vec<u32> = all
                .get(k)
                .ok_or("late vote")?
                .iter()
                .enumerate()
                .filter(|(i, _)| (u32::from(it.committees) >> i) & 1 == 1)
                .flat_map(|(_, members)| members.iter().copied())
                .collect();
            if indices.len() != it.counts.len() {
                return Err("wrong member count".into());
            }
            let signed: Vec<u32> =
                indices.iter().zip(&it.counts).filter_map(|(&i, &c)| (c != 0).then_some(i)).collect();
            let keys: Vec<_> = signed.iter().map(|i| r.entries[*i as usize].key_id).collect();
            if item.keys != keys {
                return Err("validator vote key mismatch".into());
            }
            items.push(json!({"encoded":hex(bytes),"slot":v.slot,"head":hex(&v.head),"day":day,
                "sourceEpoch":v.source.epoch,"sourceRoot":hex(&v.source.root),
                "targetEpoch":v.target.epoch,"targetRoot":hex(&v.target.root),"rosterRoot":hex(&v.roster_root),
                "digest":hex(&v.digest(g.network_id())),"committees":it.committees,"counts":it.counts,
                "committeeIndices":indices,"keyIndices":signed,"keyIds":keys.iter().map(|x|hex(x)).collect::<Vec<_>>(),
                "signature":hex(&it.signature),"uncompressed":g2(&it.signature)?}));
        }
        Ok(items)
    }
    pub(crate) fn push(&mut self, g: &Genesis, driver: &Driver, held: &Held, b: &Block) -> Result<()> {
        let a = &held.applied;
        let h = &b.header;
        let raw = b.encode();
        let network = g.network_id();
        let context = &b.body.section(SEC_CONTEXT).ok_or("no context")?.items[0];
        let ctx = BlockContext::decode(context).map_err(|e| format!("context decode {e:?}"))?;
        let state = driver.chain().tree().head_state();
        for r in &a.fixes {
            self.roster_heights.insert(r.day, h.height);
            self.add_roster(r)?
        }
        for d in &a.slot.draws {
            self.draws.insert(d.epoch, *d);
        }
        // If a skipped epoch had no draw, a delayed item may still name it.
        for epoch in a.votes.items.iter().map(|i| i.vote.target.epoch).chain([ctx.epoch]) {
            if self.draws.contains_key(&epoch) {
                continue;
            }
            let first_slot = g.schedule.epoch_first_slot(epoch).ok_or("epoch start")?;
            let rules = g.schedule.rules_at(first_slot).ok_or("epoch rules")?;
            let day = u32::try_from(g.schedule.cycle_day(first_slot).ok_or("epoch day")?)?;
            let n = u32::try_from(self.rosters.get(&day).ok_or("epoch roster")?.entries.len())?;
            let slots_per_epoch = rules.slots_per_epoch;
            let k = committees::per_slot(n, slots_per_epoch, rules.committee_cap, rules.max_committees_per_slot);
            let seed = committees::seed(network, epoch, &committees::seed_mix(state, epoch)?);
            self.draws.insert(epoch, committees::EpochDraw { epoch, first_slot, day, slots_per_epoch, n, k, seed });
        }
        let votes = self.votes(g, b, held)?;
        let m = copy::match_bytes(&raw, network, &g.schedule, &KeysBls::new())?;
        if h.network_id != *network
            || m.root() != h.block_root()
            || keccak256(&a.commitment.words().concat()) != h.state_commitment
        {
            return Err("network, root or state mismatch".into());
        }
        let mut sections = Vec::new();
        let mut txs = Vec::new();
        for (s, (id, root)) in b.body.sections.iter().zip(&m.body_roots().sections) {
            let mut leaves = Vec::new();
            for (i, bytes) in s.items.iter().enumerate() {
                if *id == SEC_TXS {
                    let tx = SignedTx::decode_admitted(bytes, g.schedule.rules_at(h.slot).ok_or("tx rules")?)
                        .map_err(|e| format!("tx decode {e:?}"))?;
                    let sigs = tx.signatures_ce();
                    let r = &a.results[i];
                    if r.tx_id != m.tx_ids()[i] {
                        return Err("tx result mismatch".into());
                    }
                    leaves.push(Abi::tagged("6529.TxLeaf.v1").bytes32(&r.tx_id).bytes32(&keccak256(&sigs)).hash());
                    txs.push(json!({"id":hex(&r.tx_id),"encoded":hex(bytes),"signatures":hex(&sigs),
                        "code":r.code,"detail":r.detail,"feePaid":r.fee_paid.to_string(),"ruUsed":r.ru_used}));
                } else {
                    leaves.push(roots::item_leaf(*id, bytes));
                }
            }
            if *id != s.id || roots::section_root(&leaves) != *root {
                return Err("section root mismatch".into());
            }
            let leaf = Abi::tagged("6529.BodySectionLeaf.v1").uint((*id).into()).bytes32(root).hash();
            sections.push(json!({"id":id,"root":hex(root),"leaf":hex(&leaf),
                "items":s.items.iter().map(|i|hex(i)).collect::<Vec<_>>(),
                "leaves":leaves.iter().map(|i|hex(i)).collect::<Vec<_>>() }));
        }
        let first = a
            .votes
            .first
            .iter()
            .map(|v| {
                json!({"slot":v.slot,"keyId":hex(&v.key_id),
            "index":v.index,"weight":v.weight,"w":v.w})
            })
            .collect::<Vec<_>>();
        let counts = a
            .votes
            .ffg
            .iter()
            .map(|v| {
                json!({"keyId":hex(&v.key_id),
            "weight":v.weight,"target":format!("{:?}",v.target)})
            })
            .collect::<Vec<_>>();
        let f = chain_exec::typed::get::<Finality, _>(state, &chain_state::keys::finality())?;
        if f.finalized != held.checkpoints.finalized || f.curr_justified != held.checkpoints.justified {
            return Err("native finality mismatch".into());
        }
        let mut value = json!({"raw":hex(&raw),"header":hex(&h.encode()),"body":hex(&b.body.encode()),
            "slot":h.slot,"height":h.height,"epoch":ctx.epoch,"day":ctx.cycle_day,"timeMs":ctx.time_ms,
            "rule":h.rule_version,"network":hex(network),"root":hex(&m.root()),"parent":hex(&h.parent_root),
            "proposer":hex(&h.proposer_key_id),"rank":a.rank,"proposerPubkey":hex(&a.proposer.pubkey),
            "context":hex(context),"state":hex(&a.commitment.words().concat()),"stateCommitment":hex(&h.state_commitment),
            "fieldsHash":hex(&h.fields_hash()),"resultsRoot":hex(&h.results_root),"bodyRoot":hex(&h.body_root),
            "bodyBytes":h.body_bytes,"sections":sections,"txs":txs,"votes":votes,"first":first,"counts":counts});
        value.as_object_mut().unwrap().extend(json!({
            "randaoMix":hex(&ctx.randao_mix),"randaoReveal":hex(&h.randao_reveal),
            "randaoDigest":hex(&roots::randao_digest(network,ctx.epoch)),"randaoUncompressed":g2(&h.randao_reveal)?,
            "proposalDigest":hex(&h.proposal_digest(network)),"proposalSignature":hex(&h.signature),
            "proposalUncompressed":g2(&h.signature)?,"finalizedEpoch":f.finalized.epoch,"finalizedRoot":hex(&f.finalized.root),
            "justifiedEpoch":f.curr_justified.epoch,"justifiedRoot":hex(&f.curr_justified.root),
            "prevJustifiedEpoch":f.prev_justified.epoch,"prevJustifiedRoot":hex(&f.prev_justified.root),
            "bits":f.bits,"prevTargetWeight":f.prev_target_weight,"currTargetWeight":f.curr_target_weight,
            "seedMix":hex(&committees::seed_mix(state,ctx.epoch)?),"committeeSeed":hex(&self.draws[&ctx.epoch].seed),
            "due":self.draws[&ctx.epoch].due(h.slot).ok_or("slot outside epoch")?
        }).as_object().unwrap().clone());
        self.rows.push((h.height, serde_json::to_vec(&value)?));
        Ok(())
    }
    // A live observer releases a roster only once its fix block has finalized.
    // The genesis list is already pinned. A closed export keeps every fix.
    pub(crate) fn roster_bytes(&self, through: u64) -> Result<Vec<u8>> {
        let mut rosters = Vec::new();
        for (day, r) in &self.rosters {
            if self.roster_heights.get(day).copied().unwrap_or(0) > through {
                continue;
            }
            let entries = r.entries.iter().map(entry).collect::<Result<Vec<_>>>()?;
            rosters.push(json!({"day":day,"entries":entries,"root":hex(&r.record.roster_root),
                "top":hex(&r.record.top),"w":r.record.w,"x":r.record.x,"f":r.record.f,"flags":r.record.flags}));
        }
        Ok(serde_json::to_vec(&rosters)?)
    }
    fn save(self, dir: &Path) -> Result<()> {
        fs::write(dir.join("anchor.json"), serde_json::to_vec(&self.anchor)?)?;
        fs::write(dir.join("rosters.json"), self.roster_bytes(u64::MAX)?)?;
        for (height, data) in self.rows {
            fs::write(dir.join(format!("{height}.json")), data)?
        }
        Ok(())
    }
}

pub(crate) fn release_profile(g: &Genesis, pin: &Value) -> Result<Value> {
    let a = &g.anchor;
    let s = &g.schedule;
    let roster = &a.roster;
    let r = &roster.record;
    roster::verify_list(roster.day, r, &roster.entries)?;
    let entries = roster.entries.iter().map(entry).collect::<Result<Vec<_>>>()?;
    let mut schedule = Vec::new();
    let mut oldest = 0;
    let mut previous = 0;
    // profile_genesis checked all 18 entries against the selected clock.
    for e in s.entries() {
        let slot = e.activation_slot;
        let epoch = s.epoch(slot).ok_or("entry epoch")?;
        let v = s.rules_at(slot).ok_or("entry rules")?;
        // A longer window cannot bring back votes discarded by an earlier rule.
        for prior in previous..epoch {
            let rules = s.rules_at(s.epoch_first_slot(prior).ok_or("entry start")?).ok_or("entry rules")?;
            oldest = oldest.max(ffg::retention_floor(rules, prior));
        }
        previous = epoch;
        let slots_per_day = DAY_MS / u64::from(v.slot_ms);
        let epochs_per_day = slots_per_day / u64::from(v.slots_per_epoch);
        let ep_ms = u64::from(v.slot_ms) * u64::from(v.slots_per_epoch);
        let fix_epoch_offset = u64::from(v.roster_fix_ms).div_ceil(ep_ms);
        let window = (epoch..epoch + epochs_per_day)
            .find_map(|i| committees::window(v, i, oldest).map(|(lo, hi)| json!({"atEpoch":i,"from":lo,"to":hi})));
        let mut row = json!({
            "version":e.rule_version,"day":s.cycle_day(slot),"activationSlot":slot,"activationEpoch":epoch,
            "startMs":e.activation_time_ms,"paramsHash":hex(&e.params_hash),"programIdsRoot":hex(&e.program_ids_root),
            "activatedRoot":hex(&schedule_root(s.activated(slot))),"slotMs":v.slot_ms,"slotsPerEpoch":v.slots_per_epoch,
            "slotsPerDay":slots_per_day,"epochsPerDay":epochs_per_day,"epochMs":ep_ms,
            "blockSendMs":v.block_send_ms,"voteDeadlineMs":v.vote_deadline_ms,
            "committeeCap":v.committee_cap,"maxCommitteesPerSlot":v.max_committees_per_slot,
            "minVoteWeight":v.min_vote_weight,"voteInclusionEpochs":v.vote_inclusion_epochs,
            "maxValidatorKeysPerAccount":v.max_validator_keys_per_account,"maxRosterKeys":v.max_roster_keys,
            "rosterFixMs":v.roster_fix_ms,"fixEpochOffsetInDay":fix_epoch_offset,"fixSlotOffsetInDay":fix_epoch_offset*u64::from(v.slots_per_epoch),
            "faultWindowDays":v.fault_window_days,"faultExclusionFrom":v.fault_exclusion_from,"safetyExclusion":v.safety_exclusion
        });
        row.as_object_mut().unwrap().extend(
            json!({
                "proposerWindowEpochs":v.proposer_window(),"firstWindowAssumingContinuousSlots":window,
                "rosterSlotEpochPeriod":committees::ROSTER_SLOT_EPOCHS,
                "rosterSlotIndex":(v.proposer_window()>0).then(||committees::roster_slot_at(v,0)),
                "backupDelayMs":v.backup_delay(),"backupDelayAtEpochStartMs":committees::backup_delay_at(v,0,0),
                "forkChoiceVersion":v.fork_choice_version,"proposerBoostPct":v.proposer_boost_pct,
                "finalityNum":v.finality_num,"finalityDen":v.finality_den,
                "floorNum":v.floor_num,"floorDen":v.floor_den,
                "activeWindowMs":v.active_window_ms,"leaseMs":v.lease_ms,"capBps":v.cap_bps,
                "capMinParties":v.cap_min_parties,"proposerBoostWindowBps":v.proposer_boost_window_bps,
                "params":hex(&chain_tx::params::encode_params(&e.params))
            })
            .as_object()
            .unwrap()
            .clone(),
        );
        schedule.push(row);
    }
    let value = json!({
        "name":pin["name"],"releaseSha256":pin["releaseSha256"],
        "network":hex(g.network_id()),"activationMs":g.activation_ms(),"activationId":hex(&a.chain_activation_id),
        "anchorRoot":hex(&a.root),"anchorHeader":hex(&a.header.encode()),"anchorState":hex(&a.commitment.words().concat()),
        "anchorCommitment":hex(&a.header.state_commitment),"anchorMix":hex(&a.mix),"genesisFilesRoot":hex(&a.genesis_files_root),
        "firstRoster":{"day":roster.day,"root":hex(&r.roster_root),"top":hex(&r.top),"w":r.w,"x":r.x,"f":r.f,"flags":r.flags,"entries":entries},
        "scheduleRoot":hex(&schedule_root(s.entries())),"rosterSlotOffset":committees::roster_slot_offset(g.network_id()).to_string(),
        "schedule":schedule
    });
    Ok(value)
}

fn main() -> Result<()> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let (slot_ms, args) = native_history::clock_args(&args)?;
    let (profile, input, pin, output) = match args {
        [input, pin, output] => (false, input, pin, output),
        [mode, input, pin, output] if mode == Path::new("--profile") => (true, input, pin, output),
        _ => return Err("usage: native_evidence [--slot-ms MS] [--profile] INPUT PIN.json NEW_OUTPUT_DIRECTORY".into()),
    };
    let pin = serde_json::from_slice(&fs::read(pin)?)?;
    let g = native_history::profile_genesis(input, &pin, slot_ms)?;
    let release = release_profile(&g, &pin)?;
    if profile {
        fs::create_dir(output)?;
    } else {
        let mut export = Export::new(&g)?;
        native_history::replay_with(&g, input, &pin, output, |driver, held, block| {
            export.push(&g, driver, held, block)
        })?;
        export.save(output)?;
    }
    fs::write(output.join("profile.json"), serde_json::to_vec_pretty(&release)?)?;
    Ok(())
}
