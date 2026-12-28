// Included in the synthetic stock-population module of a fresh test crate.
// Native code owns committee drawing, vote encoding, signature verification,
// first inclusion, the FFG step and the strict justification predicate.
use blst::min_pk::{AggregateSignature, Signature};
use chain_exec::consensus::{votes, Cx8, RosterLists};
use chain_exec::typed::{self, Checkpoint, Participation, RandaoMix, RandaoState, ValidatorAuth};
use chain_exec::ExecError;
use chain_state::{keys as sk, State};
use chain_tx::consensus::{ChainCheckpoint, ChainVote, VoteItem};
use chain_tx::schedule::{Entry, Schedule};

const START: u64 = EPOCH * 8;

struct Seats(Vec<RosterEntry>);

impl RosterLists for Seats {
    fn len(&self, day: u32) -> Result<u32, ExecError> {
        assert_eq!(day, DAY);
        Ok(self.0.len() as u32)
    }

    fn entry(&self, day: u32, i: u32) -> Result<RosterEntry, ExecError> {
        assert_eq!(day, DAY);
        Ok(self.0[i as usize])
    }
}

fn block(network: &B32, roster: &B32, slot: u64) -> B32 {
    Abi::tagged("6529.StockVotes.Block.v1")
        .bytes32(network)
        .bytes32(roster)
        .uint(slot.into())
        .hash()
}

fn seed_state(
    seats: &Seats,
    record: &Roster,
    source: ChainCheckpoint,
    target: ChainCheckpoint,
) -> State {
    let mut s = State::new();
    typed::put(
        &mut s,
        &sk::randao_state(),
        &RandaoState {
            mix: MIX,
            last_epoch: EPOCH,
            oldest_epoch: EPOCH - 2,
            genesis_mix: MIX,
        },
    )
    .unwrap();
    typed::put(&mut s, &sk::randao_mix(EPOCH - 2), &RandaoMix { mix: MIX }).unwrap();
    typed::put(&mut s, &sk::roster(DAY), record).unwrap();
    typed::put(
        &mut s,
        &sk::checkpoint(EPOCH),
        &Checkpoint { root: target.root },
    )
    .unwrap();
    typed::put(
        &mut s,
        &sk::finality(),
        &ffg::Finality {
            curr_justified: source,
            oldest_epoch: EPOCH - 1,
            ..Default::default()
        },
    )
    .unwrap();
    // Minimal records needed by the native last-activity hook. No registry
    // or genesis derivation is implied by this constructed starting state.
    for row in &seats.0 {
        typed::put(
            &mut s,
            &sk::validator_auth(&row.account),
            &ValidatorAuth {
                auth_version: 1,
                ..Default::default()
            },
        )
        .unwrap();
    }
    s
}

fn applied(s: &mut State, cx: &Cx8<'_>, item: &VoteItem) -> votes::VotesRan {
    votes::apply(s, cx, std::slice::from_ref(item), &mut Default::default())
        .unwrap()
        .unwrap()
}

fn participation(s: &State) -> Vec<u8> {
    typed::get::<Participation, _>(s, &sk::participation(EPOCH))
        .unwrap()
        .bits
}

// An otherwise valid first inclusion is consumed on each alternate
// checkpoint view. Restoring the expected view cannot earn a second credit.
fn zero_credit_controls(s: &State, at: &Cx8<'_>, later: &Cx8<'_>, item: &VoteItem) {
    for wrong_target in [true, false] {
        let mut copy = s.copy_full();
        let start = state(s);
        if wrong_target {
            let mut wrong = item.vote.target.root;
            wrong[0] ^= 1;
            typed::put(
                &mut copy,
                &sk::checkpoint(EPOCH),
                &Checkpoint { root: wrong },
            )
            .unwrap();
        } else {
            let mut f = start;
            f.curr_justified.root[0] ^= 1;
            typed::put(&mut copy, &sk::finality(), &f).unwrap();
        }
        let first = applied(&mut copy, at, item);
        assert_eq!(first.first.len(), 1);
        assert!(first.ffg.is_empty());
        assert_eq!(first.first[0].w, 0);
        typed::put(
            &mut copy,
            &sk::checkpoint(EPOCH),
            &Checkpoint {
                root: item.vote.target.root,
            },
        )
        .unwrap();
        typed::put(&mut copy, &sk::finality(), &start).unwrap();
        let second = applied(&mut copy, later, item);
        assert!(second.first.is_empty() && second.ffg.is_empty());
        assert_eq!(state(&copy), start);
    }
}

fn state(s: &State) -> ffg::Finality {
    typed::get::<ffg::Finality, _>(s, &sk::finality()).unwrap()
}

fn sign(
    signing: &BTreeMap<B32, SecretKey>,
    seats: &Seats,
    ids: &[u32],
    counts: &[u16],
    digest: &B32,
) -> (Signature, Vec<u8>) {
    let mut signatures = Vec::new();
    let mut points = Vec::new();
    for (&i, &count) in ids.iter().zip(counts) {
        let entry = &seats.0[i as usize];
        let key = &signing[&entry.key_id];
        let pk = key.sk_to_pk();
        assert_eq!(entry.pubkey, pk.to_bytes());
        points.extend_from_slice(&pk.to_bytes());
        points.extend_from_slice(&pk.serialize());
        if count > 0 {
            let one = key.sign(digest, keys::bls::SIG_DST, &[]);
            signatures.extend(std::iter::repeat_n(one, count as usize));
        }
    }
    let refs: Vec<&Signature> = signatures.iter().collect();
    (
        AggregateSignature::aggregate(&refs, true)
            .unwrap()
            .to_signature(),
        points,
    )
}

fn sample_votes(
    entries: &[RosterEntry],
    signing: &BTreeMap<B32, SecretKey>,
    rules: &Rules,
) -> Value {
    let mut entries = entries.to_vec();
    entries.sort_unstable_by_key(|entry| entry.key_id);
    let seats = Seats(entries);
    let n = seats.0.len();
    let (record, weights) = record(&seats.0, rules);
    let roster = record.roster_root;
    let network = rules.network_id;
    let source = ChainCheckpoint {
        epoch: EPOCH - 1,
        root: block(&network, &roster, START - 8),
    };
    let target = ChainCheckpoint {
        epoch: EPOCH,
        root: block(&network, &roster, START),
    };
    let mut s = seed_state(&seats, &record, source, target);
    let sched = Schedule::new(
        vec![Entry::new(
            1,
            rules.params(),
            0,
            u64::from(DAY - 1) * 86_400_000,
        )],
        network,
    );
    let context = |slot| Cx8 {
        bls: &crate::real_bls::KeysBls,
        rosters: &seats,
        ..Cx8::bare(&sched, slot)
    };
    assert_eq!(sched.cycle_day(START), Some(u64::from(DAY)));
    assert_eq!(rules.vote_inclusion_epochs, 2);
    let draw = committees::EpochDraw::of(&s, &context(START), START).unwrap();
    let groups = draw.committees();
    let (absent_weight, absent) = groups[..7]
        .iter()
        .flatten()
        .flatten()
        .filter_map(|&i| {
            let e = seats.0[i as usize];
            e.active.then_some((e.weight, i))
        })
        .min()
        .unwrap();
    let doubled = *groups[..7]
        .iter()
        .flatten()
        .flatten()
        .find(|&&i| i != absent && seats.0[i as usize].active)
        .unwrap();
    let mut items = Vec::new();
    let mut repeat = None;
    let mut timely = 0;
    let mut first_count = 0;
    let mut credited = 0;
    for (j, group) in groups.iter().enumerate() {
        let slot = START + j as u64;
        let included = slot + 1;
        let at = context(included);
        let vote = ChainVote {
            slot,
            head: block(&network, &roster, slot),
            source,
            target,
            roster_root: roster,
        };
        let digest = vote.digest(&network);
        let ids = group.concat();
        let counts: Vec<u16> = ids
            .iter()
            .map(|&i| {
                if i == absent {
                    0
                } else if i == doubled {
                    2
                } else {
                    1
                }
            })
            .collect();
        if counts.iter().all(|&c| c == 0) {
            continue;
        }
        // This fixture covers every committee at a submitted slot. If a
        // committee is empty or absent on its own, there is no packet.
        assert!(group.iter().all(|g| g.iter().any(|&i| i != absent)));
        let (signature, points) = sign(signing, &seats, &ids, &counts, &digest);
        let item = VoteItem {
            vote,
            committees: (1u16 << group.len()) - 1,
            counts,
            signature: signature.to_bytes(),
        };
        let encoded = item.encode().unwrap();
        assert_eq!(VoteItem::decode(&encoded).unwrap(), item);
        if j == 7 {
            // As in block execution, enter epoch 402 before counting a vote
            // which could first be included at the slot-3216 boundary.
            let f = state(&s);
            timely = f.curr_target_weight;
            let step = ffg::step(
                f,
                EPOCH,
                (source.root, target.root),
                (weights, weights),
                rules,
            );
            assert_eq!(step.prev_target_weight, timely);
            assert_eq!(step.prev_justified, source);
            assert_eq!(step.curr_target_weight, 0);
            assert_eq!(
                step.curr_justified == target,
                ffg::justified(timely, weights, rules)
            );
            typed::put(&mut s, &sk::finality(), &step).unwrap();
        }
        if ids.contains(&doubled) {
            // A block cannot split the digest across two items.
            let rejected = votes::apply(
                &mut s,
                &at,
                &[item.clone(), item.clone()],
                &mut Default::default(),
            )
            .unwrap()
            .unwrap_err();
            assert_eq!(rejected.reject.code, chain_tx::codes::VOTE_REPEATED);
            if n == 6 {
                zero_credit_controls(&s, &at, &context(included + 1), &item);
                let mut wrong = item.clone();
                assert_eq!(wrong.counts, vec![2]);
                wrong.counts[0] = 1;
                let bad = votes::apply(&mut s, &at, &[wrong], &mut Default::default())
                    .unwrap()
                    .unwrap_err();
                assert_eq!(bad.reject.code, chain_tx::codes::VOTE_SIGNATURE);
            }
            repeat = Some(item.clone());
        }
        let ran = applied(&mut s, &at, &item);
        let delta = ran.ffg.iter().map(|f| f.weight).sum::<u64>();
        first_count += ran.first.len();
        credited += ran.ffg.len();
        let f = state(&s);
        items.push(json!({
            "slot":slot,"included":included,"wire":hex(&encoded),"digest":hex(&digest),
            "affine":hex(&signature.serialize()),"points":hex(&points),"indices":ids,
            "first":ran.first.len(),"credited":ran.ffg.len(),"delta":delta,
            "current":f.curr_target_weight,"previous":f.prev_target_weight,"bits":hex(&participation(&s))
        }));
    }
    let before = state(&s);
    let bits = participation(&s);
    let repeated = applied(&mut s, &context(START + 9), &repeat.unwrap());
    assert!(repeated.first.is_empty() && repeated.ffg.is_empty());
    assert_eq!(state(&s), before);
    assert_eq!(bits, participation(&s));
    let total = before.prev_target_weight;
    assert_eq!(before.curr_target_weight, 0);
    assert_eq!(total, record.x - absent_weight);
    assert_eq!(first_count, n - 1);
    let strict = minimum(weights, rules);
    assert!(ffg::justified(total, weights, rules));
    // Separate projection with no new epoch-402 target weight. This is
    // the next threshold check, not a signed execution of another epoch.
    let next = ffg::step_detail(
        before,
        EPOCH + 1,
        (target.root, block(&network, &roster, START + 8)),
        (Some(weights), Some(weights)),
        rules,
    );
    assert_eq!(next.justified, vec![(EPOCH, total)]);
    assert!(ffg::justified(strict, weights, rules));
    assert!(!ffg::justified(strict - 1, weights, rules));
    json!({
        "synthetic":true,"keys":n,"root":hex(&roster),"firstSlot":START,
        "network":hex(&network),"seed":hex(&draw.seed),"source":hex(&source.root),"target":hex(&target.root),
        "absent":absent,"absentWeight":absent_weight,"doubled":doubled,"minimumVote":strict,
        "first":first_count,"credited":credited,"bits":hex(&bits),
        "timely":timely,"late":total-timely,"total":total,
        "justifiedBefore":ffg::justified(timely,weights,rules),
        "justifiedAfter":ffg::justified(total,weights,rules),"items":items
    })
}

pub(super) fn run_votes() {
    let rules = Rules::v1(keccak256(b"6529.RosterCostTest.network"));
    let mut signing = BTreeMap::new();
    let mut entries = Vec::new();
    for i in 0..4096 {
        let e = fixture(i);
        let seed = Abi::tagged("6529.StockPopulation.Fixture.v1")
            .uint(i as u128)
            .hash();
        let key = SecretKey::key_gen(&seed, &[]).unwrap();
        assert_eq!(key.sk_to_pk().to_bytes(), e.pubkey);
        assert!(signing.insert(e.key_id, key).is_none());
        entries.push(e);
    }
    for n in [6, 32, 128, 512, 1000, 1601, 2000, 4096] {
        println!("{}", sample_votes(&entries[..n], &signing, &rules));
    }
}
