//! Fixed trial 03 public schedule, voting and FFG. Requires the pinned
//! execution guest and an independent prior replay through slot 287.
use super::{hash, word};
pub(super) type Word = [u8; 32];
pub(super) fn tag(name: &[u8], values: &[Word]) -> Word {
    let mut encoded = Vec::from(hash(name));
    encoded.extend(values.as_flattened());
    hash(&encoded)
}
pub(super) fn from_hex(s: &str) -> Word {
    let mut word = [0u8; 32];
    for (i, byte) in word.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&s[2 * i..2 * i + 2], 16).expect("fixed fixture constant");
    }
    word
}

#[derive(Clone, Copy)]
struct Voter {
    id: Word,
    account: Word,
    weight: u64,
}
fn roster(second: bool) -> Vec<Voter> {
    let rows = [
        (
            "011fc4b5843a9773b1eef80da6f8ded287b55d8bc7b648c989160abe29a4c734",
            "000000000000000000000000a4bbd5f1c81207354f101091ebc8c757294b9b81",
            18000,
        ),
        (
            "44f88584ad5024e68819a80f092c79cdc0d33451a871b82f8a0351c2a07a61e6",
            "000000000000000000000000e88d2b15495692736e0c36ec09bbbda81b623eeb",
            17000,
        ),
        (
            "5bc40fb266b15db0d80ec14105b1ef2b10882388e73802989f72fe2d482ae9f8",
            "000000000000000000000000c1c5e40234f497b08aa95594622b518aa89db674",
            19000,
        ),
        (
            "6f88208922213c5748fe9533dfdd5428108a326463220d4fca08eb14ecabac9c",
            "00000000000000000000000002fb8c13c1483ff7803d2fc38910c0028896103e",
            16500,
        ),
        (
            "82c16216fbf25e3264404324aa3b2bdd4051110df4fd46b9ee2dc64a3fc698f7",
            "0000000000000000000000001b874c6f38036bfa20511e4e45e1febb50d31d95",
            17500,
        ),
        (
            "8df2ee556ee0ab17ea82596f6b6833e4f9656183efaa5450915cbf4381a4d169",
            "000000000000000000000000d904c6650345a7aacc1ef788221d763cd0332768",
            18500,
        ),
    ];
    let mut out = rows
        .map(|(key, account, weight)| Voter {
            id: from_hex(key),
            account: from_hex(account),
            weight,
        })
        .to_vec();
    if second {
        out.remove(2);
        out[0].weight += 2500;
    }
    out
}
fn roster_root(day: u64, people: &[Voter]) -> Word {
    let mut nodes: Vec<(Word, u64)> = people
        .iter()
        .map(|x| {
            (
                tag(
                    b"6529.ChainRosterLeaf.v1",
                    &[x.id, x.account, word(x.weight), word(0), word(1)],
                ),
                x.weight,
            )
        })
        .collect();
    while nodes.len() > 1 {
        nodes = nodes
            .chunks(2)
            .map(|pair| match pair {
                [(a, x), (b, y)] => (
                    tag(b"6529.MerkleSumNode.v1", &[*a, word(*x), *b, word(*y)]),
                    x + y,
                ),
                [one] => *one,
                _ => unreachable!(),
            })
            .collect()
    }
    let (root, total) = nodes[0];
    tag(
        b"6529.ChainRosterRoot.v1",
        &[
            word(day),
            word(people.len() as u64),
            root,
            word(total),
            word(total),
            word(0),
        ],
    )
}

fn shuffle(network: Word, epoch: u64, mix: Word, count: usize) -> Vec<usize> {
    let seed = tag(b"6529.ChainCommittees.v1", &[network, word(epoch), mix]);
    let mut perm = (0..count).collect::<Vec<_>>();
    for step in 0..count - 1 {
        let h = tag(b"6529.ChainShuffle.v1", &[seed, word((step / 4) as u64)]);
        let pos = step % 4 * 8;
        let sample = u64::from_be_bytes(h[pos..pos + 8].try_into().unwrap());
        perm.swap(count - 1 - step, (sample % (count - step) as u64) as usize);
    }
    perm
}
fn primary(
    network: Word,
    slot: u64,
    mix: Word,
    entries: &[Voter],
    mask: u8,
) -> Result<usize, String> {
    let mut order = (0..entries.len()).collect::<Vec<_>>();
    let total = entries.iter().map(|x| x.weight).sum::<u64>();
    let mut ticket = if slot >= 576 && slot % 32 == 0 {
        order.sort_by_key(|i| (entries[*i].account, entries[*i].id));
        let digest = tag(b"6529.ChainRosterSlot.v1", &[network]);
        let offset = u64::from_be_bytes(digest[..8].try_into().unwrap());
        let sample = (slot / 32)
            .wrapping_mul(0x9e3779b97f4a7c15)
            .wrapping_add(offset);
        (total as u128 * sample as u128 >> 64) as u64
    } else {
        let eligible = order
            .iter()
            .filter(|i| mask & (1 << **i) != 0)
            .map(|i| entries[*i].weight)
            .sum::<u64>();
        let denominator = if eligible > total / 2 {
            order.retain(|i| mask & (1 << *i) != 0);
            eligible
        } else {
            total
        };
        let h = tag(b"6529.ChainProposer.v1", &[network, word(slot), mix]);
        h.into_iter().fold(0u128, |r, b| {
            ((r << 8) + u128::from(b)) % u128::from(denominator)
        }) as u64
    };
    for i in order {
        if ticket < entries[i].weight {
            return Ok(i);
        }
        ticket -= entries[i].weight;
    }
    Err("proposer out of range".into())
}

#[derive(Clone, Copy)]
struct Finality {
    bits: u8,
    previous: u64,
    current: u64,
    finalized: u64,
    prior_weight: u64,
    current_weight: u64,
    oldest: u64,
}
fn justified(weight: u64, epoch: u64) -> bool {
    // All trial entries are active and non-first. Both roster totals
    // are rederived, from each target epoch's own roster.
    let w: u64 = if epoch < 72 { 106500 } else { 90000 };
    let (x, f) = (w, 0);
    6 * weight > 2 * (2 * x).max(w.saturating_sub(f))
}
impl Finality {
    fn step(&mut self, entering: u64) -> Result<(), String> {
        let e = entering - 1;
        let old = *self;
        self.previous = old.current;
        self.bits = old.bits << 1 & 15;
        if justified(old.prior_weight, e - 1) {
            self.bits |= 2;
            self.current = e - 1;
        }
        if justified(old.current_weight, e) {
            self.bits |= 1;
            self.current = e;
        }
        for (mask, source, delta) in [
            (14, old.previous, 3),
            (6, old.previous, 2),
            (7, old.current, 2),
            (3, old.current, 1),
        ] {
            if self.bits & mask == mask && source + delta == e {
                self.finalized = source
            }
        }
        if self.finalized < old.finalized {
            return Err("finality regressed".into());
        }
        self.prior_weight = old.current_weight;
        self.current_weight = 0;
        self.oldest = self
            .oldest
            .max(entering - if entering < 72 { 1 } else { 7 });
        Ok(())
    }
    fn digest(&self, words: &[Word]) -> Word {
        let mut ce = vec![0x0c, 0x1a, 0, 1, self.bits];
        for epoch in [self.previous, self.current, self.finalized] {
            ce.extend(epoch.to_be_bytes());
            ce.extend(words[epoch as usize - 1]);
        }
        for n in [self.prior_weight, self.current_weight, self.oldest] {
            ce.extend(n.to_be_bytes());
        }
        hash(&ce)
    }
}

fn proposer_mask(epoch: u64, oldest: u64, seen: &[u8; 78], lists: &[Vec<Voter>; 2]) -> u8 {
    if epoch < 72 || epoch - 7 < oldest {
        return 0;
    }
    let mut result = 0u8;
    for (i, row) in lists[1].iter().enumerate() {
        for prev in epoch - 7..=epoch - 4 {
            let history = &lists[usize::from(prev >= 72)];
            if history
                .iter()
                .enumerate()
                .any(|(j, p)| row.id == p.id && seen[prev as usize] & (1 << j) != 0)
            {
                result |= 1 << i;
                break;
            }
        }
    }
    result
}

pub(super) fn finality(words: &[Word]) -> Result<(), String> {
    let lists = [roster(false), roster(true)];
    if words[10] != roster_root(20746, &lists[0])
        || words[11] != roster_root(20747, &lists[0])
        || words[12] != roster_root(20748, &lists[1])
    {
        return Err("different daily roster".into());
    }
    let mut f = Finality {
        bits: 15,
        previous: 33,
        current: 34,
        finalized: 33,
        prior_weight: 106500,
        current_weight: 88000,
        oldest: 34,
    };
    let mut records = Vec::from(hash(b"6529.Pilot.FinalityRecords.v1"));
    records.extend(word(330));
    records.extend(f.digest(words));
    let mut transcript = Vec::from(hash(b"6529.Pilot.RotationDraw.v1"));
    for list in &lists {
        for entry in list {
            transcript.extend(word(entry.weight));
        }
    }
    let mut votes = 0;
    let mut scheduled = [None; 329];
    let mut seen = [0u8; 78];
    seen[34] = 63;
    seen[35] = 31;
    let mut masks = Vec::new();
    let mut support = [0u64; 2];
    for epoch in 36..=77u64 {
        // The last signed duty is included after this step and its weight
        // never enters the step's numerator.
        if epoch == 72
            && (f.finalized != 69
                || f.current_weight != 90000
                || seen[71] != 55
                || words[30] != word(f.current_weight))
        {
            return Err("different pre-rotation support".into());
        }
        if epoch == 72 || epoch == 76 {
            support[((epoch - 72) / 4) as usize] = f.current_weight;
        }
        f.step(epoch)?;
        if (epoch == 71 && f.finalized != 69) || (epoch == 75 && f.finalized != 73) {
            return Err("missing realized checkpoint".into());
        }
        let network = words[1];
        let mix = words[epoch as usize + 41];
        let list = &lists[usize::from(epoch >= 72)];
        let perm = shuffle(network, epoch, mix, list.len());
        let mask = proposer_mask(epoch, f.oldest, &seen, &lists);
        masks.push(mask);
        for k in 0..8usize {
            let slot = epoch * 8 + k as u64;
            if slot > 616 {
                break;
            }
            let position = (slot - 288) as usize;
            let proposer = primary(network, slot, mix, list, mask)?;
            let committee = &perm[k * list.len() / 8..(k + 1) * list.len() / 8];
            let voter = match committee {
                [] => None,
                [5] if slot == 311 => None,
                [_] if slot == 311 => return Err("different missed voter".into()),
                [ix] => Some(*ix),
                _ => return Err("unsupported committee".into()),
            };
            scheduled[position] = voter;
            transcript.extend([1 + proposer as u8, voter.map_or(0, |i| 1 + i as u8)]);
            if position != 0
                && let Some(ix) = scheduled[position - 1]
            {
                let duty = (slot - 1) / 8;
                let who = lists[usize::from(duty >= 72)][ix];
                let bits = &mut seen[duty as usize];
                if *bits & (1 << ix) != 0 {
                    return Err("repeat participant".into());
                }
                *bits |= 1 << ix;
                votes += 1;
                if duty == epoch && duty - 1 == f.current {
                    f.current_weight += who.weight;
                } else if duty + 1 == epoch && duty - 1 == f.previous {
                    f.prior_weight += who.weight;
                } else {
                    return Err("different vote source".into());
                }
                if slot == 576 && (ix != 3 || who.id != lists[1][2].id || who.weight != 16500) {
                    return Err("different late key".into());
                }
            }
            if slot == 576
                && (f.prior_weight != 106500
                    || f.current_weight != 0
                    || seen[71] != 63
                    || words[31] != word(f.prior_weight))
            {
                return Err("different carried vote accounting".into());
            }
            records.extend(f.digest(words));
        }
    }
    if votes != 240
        || masks.len() != 42
        || masks[..41] != [0; 41]
        || masks[41] != 31
        || words[29] != word(31)
        || f.finalized != 75
        || f.oldest != 70
        || !justified(support[0], 71)
        || !justified(support[1], 75)
    {
        return Err("incomplete projected support".into());
    }
    transcript.extend(masks);
    if hash(&transcript) != words[27] {
        return Err("different proposer, committee or participation assignment".into());
    }
    if hash(&records) != words[28] {
        return Err("different projected finality".into());
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn boundaries() {
        for (epoch, n) in [(71, 71000), (72, 60000)] {
            assert!(!justified(n, epoch));
            assert!(justified(n + 1, epoch));
        }
    }
    #[test]
    fn retention_and_index_change() {
        let mut seen = [0u8; 78];
        seen[70] = 1 << 3;
        let lists = [roster(false), roster(true)];
        assert_eq!(proposer_mask(76, 70, &seen, &lists), 0);
        assert_eq!(proposer_mask(77, 70, &seen, &lists), 1 << 2);
        seen[70] = 1 << 2;
        assert_eq!(proposer_mask(77, 70, &seen, &lists), 0);
    }
}
