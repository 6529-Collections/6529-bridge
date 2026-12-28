//! One dense, isolated synthetic lineage with a single pinned origin.
use crate::{
    bootstrap::{self, Result, FIRST, LAST, N},
    compact, evidence, native_history as nh,
};
use chain_block::{
    codec::{Block, SEC_CONTEXT, SEC_SYSTEM, SEC_TXS, SEC_VOTES},
    frame::{slot_step, Inputs},
    propose::{assemble, Contents},
    roots,
};
use chain_exec::{
    attest::{self, TdhAttest},
    consensus::{committees, roster::Fixed},
    tdh::HeldLists,
};
use chain_node::{
    driver::inbox::{Peer, Pushed, Received},
    engine::{
        daily::{Daily, GivenDays},
        lists::Rosters,
    },
    genesis::Genesis,
    store::mem::MemStore,
};
use chain_tx::{
    consensus::{ChainCheckpoint, ChainVote, VoteItem},
    hash::{hex, keccak256, B32, ZERO32},
    sig::Native,
};
use keys::{
    bls,
    chain_signer::{ChainSigner, TdhAttestation},
    digests,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fs::{self, File},
    io::{Read, Write},
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc,
    },
    time::Instant,
};

const SLOT_DAY: u64 = 288;
const MONTH: u64 = 31 * SLOT_DAY + 24;
const YEAR: u64 = 366 * SLOT_DAY + 24;
const PIN: &str = "398767a94ba2d41dd4c096618b34bfafbaec128f585b7df17ef4dd6ef42cb2ab";
const BOOT: &str = "668ae022b474ebb2115c8ffbf3d4ca4688aecbb1cd918e2a8cc7ec3f22ece824";
const ENDS: [u64; 7] = [1, 7, 17, 30, 31, 365, 366];

fn digest(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}

fn inputs(root: &Path) -> Result<(Genesis, Value, GivenDays, HeldLists)> {
    let public = root.join("public");
    let anchor = include_bytes!("anchor.json");
    assert_eq!(digest(anchor), PIN);
    let anchor: Value = serde_json::from_slice(anchor)?;
    let raw = fs::read(public.join("BOOTSTRAP.json"))?;
    assert_eq!(digest(&raw), BOOT);
    assert_eq!(anchor["bootstrapSha256"], BOOT);
    for f in [
        "identities",
        "network-id",
        "release-schedule",
        "roster",
        "schedule",
    ] {
        assert_eq!(
            anchor["files"][f],
            digest(&fs::read(public.join("genesis").join(f))?)
        );
    }
    bootstrap::verify(root)?;
    let pin: Value = serde_json::from_slice(&raw)?;
    let g = nh::profile_genesis(&public, &pin, 300_000)?;
    assert_eq!(anchor["genesisRoot"], hex(&g.anchor.root));
    assert_eq!(anchor["network"], hex(g.network_id()));
    let (days, _) = nh::load_days(&public, &pin)?;
    let mut held = HeldLists::new();
    for d in FIRST..=LAST {
        let own = days.day(d).ok_or("missing day")?;
        held.insert_lists(d, own.lists.clone())?;
    }
    Ok((g, pin, days, held))
}

struct Author {
    keys: BTreeMap<B32, ChainSigner>,
    rosters: BTreeMap<u32, Fixed>,
    days: GivenDays,
    held: HeldLists,
    epoch_root: B32,
}

impl Author {
    fn new(root: &Path, g: &Genesis, days: GivenDays, held: HeldLists) -> Result<Self> {
        assert_eq!(g.network_id(), &bootstrap::nid());
        let home = root.join("fixture-duty-records");
        fs::create_dir(&home)?;
        let mut keys = BTreeMap::new();
        for i in 0..N {
            let s = ChainSigner::open(&home, bootstrap::lab_bls(i), *g.network_id())?;
            assert!(keys.insert(*s.key_id(), s).is_none());
        }
        let initial = &g.anchor.roster;
        assert!(initial.entries.iter().all(|x| keys.contains_key(&x.key_id)));
        Ok(Self {
            keys,
            rosters: BTreeMap::from([(FIRST, initial.clone())]),
            days,
            held,
            epoch_root: g.anchor.root,
        })
    }

    // At slot s+1 include the signed vote for s, using s's own selected post-state.
    fn vote(&self, d: &nh::Driver, slot: u64, original: &Block) -> Result<Vec<VoteItem>> {
        if slot == 0 {
            return Ok(vec![]);
        }
        let tree = d.chain().tree();
        let head = tree.head();
        let epoch = slot / 8;
        let day = FIRST + (slot / SLOT_DAY) as u32;
        let r = &self.rosters[&day];
        let seed = committees::seed(
            &bootstrap::nid(),
            epoch,
            &committees::seed_mix(tree.head_state(), epoch)?,
        );
        let draw = committees::EpochDraw {
            epoch,
            first_slot: epoch * 8,
            day,
            slots_per_epoch: 8,
            n: N,
            k: 1,
            seed,
        };
        let due = draw.due(slot).ok_or("bad draw")?;
        if due.is_empty() {
            return Ok(vec![]);
        }
        assert_eq!(due.len(), 1);
        let key = &self.keys[&r.entries[due[0] as usize].key_id];
        let source = tree
            .get(&head)
            .ok_or("parent absent")?
            .checkpoints
            .justified;
        let target = ChainCheckpoint {
            epoch,
            root: self.epoch_root,
        };
        let roster_root = r.record.roster_root;
        let vote = ChainVote {
            slot,
            head,
            source,
            target,
            roster_root,
        };
        let request = digests::ChainVote {
            slot,
            head,
            source: digests::ChainCheckpoint {
                epoch: source.epoch,
                root: source.root,
            },
            target: digests::ChainCheckpoint {
                epoch: target.epoch,
                root: target.root,
            },
            roster_root,
        };
        // The reference was hashed in memory before opening any fixture duty records.
        let items = &original
            .body
            .section(SEC_VOTES)
            .ok_or("missing original vote")?
            .items;
        let [raw] = items.as_slice() else {
            return Err("wrong original vote count".into());
        };
        let saved = VoteItem::decode(raw).map_err(|e| format!("vote: {e:?}"))?;
        if saved.vote != vote || saved.committees != 1 || saved.counts != [1] {
            return Err("different vote duty".into());
        }
        let signature = key.sign_vote(&request)?.to_bytes();
        if signature != saved.signature {
            return Err("different voting key".into());
        }
        Ok(vec![VoteItem {
            vote,
            committees: 1,
            counts: vec![1],
            signature,
        }])
    }

    fn daily(&self, slot: u64, original: &Block) -> Result<Vec<Vec<u8>>> {
        // 04:20 UTC, safely after the 02:00 earliest apply on rules 1..4.
        if slot % SLOT_DAY != 52 {
            return Ok(vec![]);
        }
        let day = FIRST + (slot / SLOT_DAY) as u32;
        let item = self.days.day(day).ok_or("missing native TDH")?.item;
        let mut items = vec![];
        if day >= FIRST + 4 {
            let mut att = TdhAttest {
                day,
                round: day,
                day_root: attest::day_root(&item),
                history_root: ZERO32,
                history_count: 0,
                source_class: attest::CLASS_OWN_NODE,
                signers: vec![0x3f],
                aggregate: [0; 96],
            };
            let req = TdhAttestation {
                day,
                round: day,
                agree_root: att.agree_root(),
                source_class: att.source_class,
            };
            let expected = att.system_item();
            let saved = &original
                .body
                .section(SEC_SYSTEM)
                .ok_or("missing original attestation")?
                .items;
            let prefix = &expected[..expected.len() - 96];
            if !saved
                .iter()
                .any(|s| s.len() == expected.len() && s.starts_with(prefix))
            {
                return Err("different attestation duty".into());
            }
            let mut sigs = vec![];
            for entry in &self.rosters[&day].entries {
                sigs.push(self.keys[&entry.key_id].sign_attest(&req)?);
            }
            let refs: Vec<_> = sigs.iter().collect();
            att.aggregate = bls::aggregate(&refs)?.to_bytes();
            items.push(att.system_item());
        }
        items.push(item.system_item());
        Ok(items)
    }

    fn propose(&self, d: &nh::Driver, slot: u64, original: &Block) -> Result<Block> {
        let e = d.chain();
        let t = e.tree();
        let parent = t.parent(&t.head(), t.head_state()).ok_or("parent")?;
        assert_eq!(parent.slot + 1, slot);
        let inp = Inputs {
            sched: e.sched(),
            tdh: &self.held,
            rosters: &Rosters(e.store()),
            bls: e.bls(),
            secp: &Native,
            start: e.start(),
        };
        let step = slot_step(&parent, slot, &inp)?;
        let maker = &self.keys[&step.proposer().key_id];
        if original.header.proposer_key_id != *maker.key_id() || original.header.slot != slot {
            return Err("different RANDAO duty".into());
        }
        let reveal = maker.sign_randao(slot / 8)?.to_bytes();
        let contents = Contents {
            votes: self.vote(d, slot - 1, original)?,
            system: self.daily(slot, original)?,
            ..Default::default()
        };
        let unsigned = assemble(&parent, step, reveal, &contents, &inp)?
            .map_err(|e| format!("proposal {slot} refused {e:?}"))?;
        if unsigned.root() != original.header.block_root() || unsigned.block().body != original.body
        {
            return Err("different proposal duty".into());
        }
        let sig = maker.sign_proposal(slot, &unsigned.root())?.to_bytes();
        Ok(unsigned.seal(sig).0)
    }
}

fn accept(d: &mut nh::Driver, clock: &nh::Clock, g: &Genesis, b: &Block) -> Result<()> {
    let n = b.header.slot;
    let time = g.schedule.slot_start_ms(n).ok_or("no slot")?;
    clock.0.store(time, Ordering::SeqCst);
    nh::drain(d)?;
    let ms = time + 299_999;
    clock.0.store(ms, Ordering::SeqCst);
    let r = Received {
        bytes: b.encode(),
        received_ms: ms,
        ticket: None,
    };
    assert!(matches!(
        d.inboxes().blocks.push(Peer::Net("offline".into()), r),
        Pushed::Queued
    ));
    let s = nh::drain(d)?;
    let root = b.header.block_root();
    if d.chain().tree().head() != root
        || d.choice().and_then(|c| c.head()) != Some(root)
        || s.counts.checked != n
        || s.counts.kept != n
    {
        return Err(format!(
            "replay at slot {n}: {:?} {:?} {:?}",
            s.counts, s.tdh_waiting, s.alerts
        )
        .into());
    }
    Ok(())
}

fn wanted(e: u64) -> bool {
    e == 2 || e % 36 == 33 || e % 36 == 0 && ENDS.contains(&(e / 36))
}
fn need_row(h: u64) -> bool {
    if h == 1 {
        return true;
    }
    // E and the row following it, plus the immediate parent of T through U.
    for e in (h / 8).saturating_sub(3)..=h / 8 {
        if wanted(e) && (h <= e * 8 + 1 || (e * 8 + 15..=e * 8 + 24).contains(&h)) {
            return true;
        }
    }
    false
}
fn need_proof(h: u64) -> bool {
    h % 8 == 0
        && [2, 3]
            .iter()
            .any(|x| (h / 8).checked_sub(*x).is_some_and(wanted))
}
fn destination(root: &Path, label: &str) -> Result<PathBuf> {
    let p = root.join("public").join(label);
    fs::create_dir(&p)?;
    for sub in ["rows", "openings", "tips"] {
        fs::create_dir(p.join(sub))?;
    }
    fs::copy(
        root.join("public/rows/profile.json"),
        p.join("rows/profile.json"),
    )?;
    Ok(p)
}
struct Trace {
    path: PathBuf,
    export: evidence::Export,
    opened: usize,
    records: Vec<u8>,
    latest: u64,
    raw: Vec<u8>,
    leaves: Vec<u8>,
    all: Sha256,
    t: Instant,
}
impl Trace {
    fn observe(&mut self, g: &Genesis, d: &nh::Driver, b: &Block) -> Result<()> {
        let h = b.header.height;
        let tree = d.chain().tree();
        let held = tree.get(&tree.head()).ok_or("no head")?;
        let encoded = b.encode();
        self.all.update((encoded.len() as u64).to_be_bytes());
        self.all.update(&encoded);
        assert!(b.body.section(SEC_TXS).is_none());
        let context = &b.body.section(SEC_CONTEXT).ok_or("context")?.items[0];
        self.leaves
            .extend_from_slice(&chain_exec::end::history_leaf(
                h,
                g.schedule.slot_start_ms(h).unwrap(),
                &keccak256(context),
                &roots::empty_section_root(),
                0,
            ));
        if need_row(h) || !held.applied.fixes.is_empty() {
            self.export.push(g, d, held, b)?;
            let (height, row) = self.export.rows.pop().ok_or("missing row")?;
            assert_eq!(height, h);
            fs::write(self.path.join(format!("rows/{h}.json")), row)?;
        }
        if need_proof(h) {
            let mut out = BTreeMap::new();
            compact::capture(g, d, held, h / 8 - 1, &mut out)?;
            assert!(out.contains_key(&format!("{}.json", h / 8)));
            for (key, val) in out {
                fs::write(self.path.join("openings").join(key), val)?;
                self.opened += 1;
            }
        }
        let cp = held.checkpoints.finalized;
        if tree.base().height > 0 && cp.epoch > self.latest {
            let r = d
                .chain()
                .finalized_record()
                .map_err(|e| format!("{e:?}"))?
                .ok_or("no record")?;
            assert_eq!((cp.epoch, cp.root), (r.epoch, r.root));
            assert_eq!(r.root, tree.base().root);
            self.latest = r.epoch;
            self.raw = r.encode();
            let rec = json!({"height":r.header.height,"slot":r.header.slot,"epoch":r.epoch,
                "rule":r.header.rule_version,"root":hex(&r.root),"seenAtHeight":h,"seenAtSlot":h,
                "recordSha256":digest(&self.raw)});
            writeln!(&mut self.records, "{rec}")?;
        }
        Ok(())
    }
    fn checkpoint(&self, g: &Genesis, d: &nh::Driver, pin: &Value, h: u64) -> Result<Value> {
        let tree = d.chain().tree();
        let r = d
            .chain()
            .finalized_record()
            .map_err(|e| format!("{e:?}"))?
            .ok_or("no durable record")?;
        let tip = json!({"name":pin["name"],"genesisRoot":pin["genesisRoot"],"releaseSha256":pin["releaseSha256"],
            "daysSha256":pin["daysSha256"],"slotMs":300000,"tdhFromSlot":null,"network":hex(g.network_id()),
            "height":h,"slot":h,"head":hex(&tree.head()),"historySha256":hex(&self.all.clone().finalize()),
            "finalizedHeight":r.header.height,"finalizedSlot":r.header.slot,"finalizedRoot":hex(&r.root),
            "finalizedEpoch":r.epoch,"recordSha256":digest(&self.raw),"leavesSha256":digest(&self.leaves),
            "recordListSha256":digest(&self.records),"openingCount":self.opened,
            "elapsedMs":self.t.elapsed().as_millis() as u64,"peakWorkingSetBytes":null,
            "resumedHeight":0,"bootstrapSha256":BOOT,"externalPinSha256":PIN});
        fs::write(
            self.path.join(format!("tips/{h}.json")),
            serde_json::to_vec_pretty(&tip)?,
        )?;
        Ok(tip)
    }
    fn finish(&self, tip: &Value) -> Result<()> {
        fs::write(self.path.join("rows/records.jsonl"), &self.records)?;
        fs::write(self.path.join("rows/record.bin"), &self.raw)?;
        fs::write(
            self.path.join("rows/anchor.json"),
            serde_json::to_vec(&self.export.anchor)?,
        )?;
        fs::write(
            self.path.join("rows/rosters.json"),
            self.export.roster_bytes(u64::MAX)?,
        )?;
        fs::write(self.path.join("leaves.bin"), &self.leaves)?;
        fs::write(self.path.join("tip.json"), serde_json::to_vec_pretty(tip)?)?;
        Ok(())
    }
}

fn read_frame(input: &mut impl Read) -> Result<Option<Vec<u8>>> {
    let mut n = [0u8; 8];
    if input.read(&mut n[..1])? == 0 {
        return Ok(None);
    }
    input.read_exact(&mut n[1..])?;
    let len = u64::from_be_bytes(n);
    if !(1..=1_000_000).contains(&len) {
        return Err("invalid signed journal length".into());
    }
    let mut b = vec![0; len as usize];
    input.read_exact(&mut b)?;
    Ok(Some(b))
}

pub fn run(root: &Path, label: &str, reference: &Path) -> Result<()> {
    // Never accept a custom pin, signer, network, duration or replacement branch.
    let (end, pin) = match label {
        "month" => (
            MONTH,
            "b96ae6aa8f29c132c295d984c2df801fe3da43182af3c7dca72c55405bc85fa4",
        ),
        "year" => (
            YEAR,
            "92718c0cb60437cf7d1c00fcabc5c5d85e5cebee46caf5c51e7c8dd3c064b549",
        ),
        _ => return Err("unknown snapshot".into()),
    };
    let mut archive = vec![];
    File::open(reference)?
        .take(128 * 1024 * 1024 + 1)
        .read_to_end(&mut archive)?;
    if digest(&archive) != pin {
        return Err("unrecognized signed archive".into());
    }
    let mut input = archive.as_slice();
    fs::create_dir(root)?;
    bootstrap::produce(root)?;
    let (g, pin, days, held) = inputs(root)?;
    let clock = Arc::new(nh::Clock(AtomicU64::new(g.activation_ms())));
    let mut d = nh::open(&g, &clock, &days, MemStore::new(), None)?;
    let mut author = Author::new(root, &g, days, held)?;
    let mut out = Trace {
        path: destination(root, label)?,
        export: evidence::Export::new(&g)?,
        opened: 0,
        records: vec![],
        latest: 0,
        raw: vec![],
        leaves: vec![],
        all: Sha256::new(),
        t: Instant::now(),
    };
    let mut packed = File::create(out.path.join("blocks.bin"))?;
    for h in 1..=end {
        let raw = read_frame(&mut input)?.ok_or("short archive")?;
        let original = Block::decode(&raw).map_err(|e| format!("CE at {h}: {e:?}"))?;
        assert_eq!(original.header.network_id, *g.network_id());
        assert_eq!(original.header.parent_root, d.chain().tree().head());
        assert_eq!((original.header.height, original.header.slot), (h, h));
        let b = author.propose(&d, h, &original)?;
        let ce = b.encode();
        if ce != raw {
            return Err(format!("changed encoding at slot {h}").into());
        }
        packed.write_all(&(ce.len() as u64).to_be_bytes())?;
        packed.write_all(&ce)?;
        accept(&mut d, &clock, &g, &b)?;
        let tree = d.chain().tree();
        let selected = tree.head();
        for fixed in &tree.get(&selected).unwrap().applied.fixes {
            assert_eq!(fixed.entries.len(), N as usize);
            assert_eq!((fixed.record.w, fixed.record.x, fixed.record.f), (6, 6, 0));
            assert!(author.rosters.insert(fixed.day, fixed.clone()).is_none());
        }
        if h % 8 == 0 {
            author.epoch_root = selected
        }
        out.observe(&g, &d, &b)
            .map_err(|e| format!("observe at {h}: {e}"))?;
        if h % SLOT_DAY == 0 {
            eprintln!(
                "height {h} finalized {} elapsed {:.2}s",
                out.latest,
                out.t.elapsed().as_secs_f64()
            );
        }
        if h >= 40 && h % 8 == 0 && wanted(h / 8 - 3) {
            let tip = out.checkpoint(&g, &d, &pin, h)?;
            assert_eq!(tip["finalizedEpoch"].as_u64(), Some(h / 8 - 2));
            if h == end {
                if !input.is_empty() {
                    return Err("trailing bytes".into());
                }
                packed.sync_all()?;
                out.finish(&tip)?;
            }
        }
    }
    Ok(())
}
