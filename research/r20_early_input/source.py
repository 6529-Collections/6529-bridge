"""Earliest same-day support for the sealed 256f and 1024g histories.

Inputs come from research.r20_large_input.source.load. The reader checks
state openings and native arithmetic. The destination remains responsible
for BLS, authenticated roster transitions, and independently verifying E.
"""

from eth_hash.auto import keccak

from finality.codec import h, hx
from identity.verify import member
from reader.codec import check, num, u
from research.r20_compact.replay import keys
from research.r20_compact.source import point, tx_item
from research.r20_large_input import source as native
from research.r20_large_input.frames import aggregate, sections
from research.r20_native.replay import describe
from research.r20_reuse.outbound import state_of
from tools.r19.compact import justified
from tools.r19.state_fixture import verify_absent

from .votes import Finality, include, positions, weight

SLOTS = (*(264 + 288 * i for i in range(21)), 6064)
PREVIOUS = dict(zip(SLOTS, (0, *SLOTS[:-1]), strict=True))
FINAL = bytes.fromhex("0c1a")


def grouped(raw, slot, seats):
    """Decode the single aggregate in an already authenticated native frame."""
    body = raw[422 + 25 * num(raw[322:326]) :]
    votes = [item for tag, items in sections(body) if tag == 3 for item in items]
    check(len(votes) == 1 and slot > 1, "expected one vote group")
    return aggregate(votes[0], slot, native.width(seats))


def ancestry(raw, a, old, slot):
    """Check the unchanged A+1 opening against E's native history accumulator."""
    context, section, count = tx_item(a.frames[old])
    parent = describe(a.frames[old - 1])[1] if old else a.initial[2]
    check(
        len(raw) >= 167
        and raw[:166] == b"\x01\x01" + context + section + u(count, 4)
        and context[32:64] == parent
        and len(raw) == 167 + raw[166] * 32,
        "wrong predecessor",
    )
    node = h(
        "TxHistoryLeaf.v2",
        old + 1,
        a.frames[old][1][3],
        keccak(context),
        section,
        count,
    )
    cursor, index, n = 167, old, slot
    while n > 1:
        if index ^ 1 < n:
            sibling = raw[cursor : cursor + 32]
            check(len(sibling) == 32, "short ancestry")
            cursor += 32
            pair = (sibling, node) if index & 1 else (node, sibling)
            node = h("MerkleNode.v1", *pair)
        index //= 2
        n = (n + 1) // 2
    check(
        cursor == len(raw)
        and h("TxHistory.v2", slot, node) == a.frames[slot - 1][1][15],
        "ancestry mismatch",
    )


def opened(a, slot, state, family, epoch=None, *, absent=False):
    key = u(family, 2) + (b"" if epoch is None else u(epoch))
    proof = a.paths.get(slot, {}).get(hx(key))
    check(type(proof) is bytes, "missing native opening")
    if absent:
        verify_absent(state, key, proof)
        return None
    return member(hx(proof), state.fields, state.words, key)


def proposer(epoch, i, rows, eligible, network, version, seed):
    """Select one primary, without consulting a later proposal."""
    total = sum(r[-1] for r in rows)
    power = weight(eligible, rows)
    if version >= 3 and epoch % 4 == 0 and i == (0 if version == 3 else 1):
        order = native.account_order(rows)
        off = num(h("ChainRosterSlot.v1", network)[:8])
        rank = total * ((off + epoch // 4 * 0x9E3779B97F4A7C15) % (1 << 64)) >> 64
    else:
        restrict = power > total // 2
        order = [j for j in range(len(rows)) if not restrict or eligible >> j & 1]
        rank = num(h("ChainProposer.v1", network, epoch * 8 + i, seed)) % (
            power if restrict else total
        )
    for j in order:
        if rank < rows[j][-1]:
            return j
        rank -= rows[j][-1]
    raise ValueError("no primary")


def _parent(link, a, slot, rows, totals):
    """Open exactly the signed P used by the unmodified V31 link."""
    t = slot // 8 + 2
    p = slot + 15
    state = link[0][1]
    version = state[1]
    header = state_of(a.frames[p - 1])
    proof_keys = keys(t, version >= 3)
    actual = [a.paths[p][k] for k in proof_keys]
    actual[7:7] = [a.paths[p + 1]["0x0c1a"], None]
    check(
        len(link[5]) == len(actual)
        and all(i == 8 or proof == link[5][i] for i, proof in enumerate(actual)),
        "wrong parent or realization proofs",
    )
    ffg = Finality.read(opened(a, p, header, 0x0C1A))
    e_root = opened(a, p, header, 0x0C18, t - 2)
    prev_root = opened(a, p, header, 0x0C18, t - 1)
    check(
        e_root == describe(a.frames[slot - 1])[1]
        and prev_root == describe(a.frames[slot + 7])[1]
        and ffg.current == (t - 2, e_root)
        and ffg.finalized[0] < t - 2
        and a.final[t - 2] == (p + 1, hx(e_root)),
        "wrong selected or previous checkpoint",
    )
    seats = len(rows)
    full = (1 << seats) - 1
    previous = native.mask(opened(a, p, header, 0x0C19, t - 1), seats)
    mixes = [opened(a, p, header, 0x0C11, j) for j in range(t - 3, t)]
    check(all(len(x) == 32 for x in mixes), "invalid mix")
    prior = native.committee(state[0], t - 1, mixes[0], seats)
    committees = native.committee(state[0], t, mixes[1], seats)
    check(
        previous == full ^ positions(prior[-1], seats)
        and weight(previous, rows) == ffg.current_weight
        and ffg.previous_weight == totals["x"],
        "wrong pre-boundary credit",
    )
    ids = set()
    if version >= 3:
        for epoch in range(t - 7, t - 3):
            mask = native.mask(opened(a, p, header, 0x0C19, epoch), seats)
            check(mask == full, "wrong lookback participation")
            voters = a.rows[native.FIRST + epoch // 36]
            ids.update(row[3] for j, row in enumerate(voters) if mask >> j & 1)
    eligible = sum(1 << i for i, r in enumerate(rows) if r[3] in ids)
    # Process P before counting the previous epoch's final group at T.
    ffg = ffg.enter(t, version, e_root, prev_root, totals)
    check(
        ffg.finalized == (t - 2, e_root)
        and ffg.previous == (t - 2, e_root)
        and ffg.current == (t - 1, prev_root),
        "T did not realize E",
    )
    return ffg, previous, prior[-1], committees, eligible, mixes[1]


def _validate(link, a, slot, old):
    seats = len(a.rows[native.FIRST])
    check(
        a.pin == bytes.fromhex(native.pins(seats)["bootstrap"])
        and 0 <= old < slot <= native.LAST - 23
        and slot % 8 == 0
        and slot // 288 == (slot + 23) // 288
        and len(link) == 7
        and not link[3]
        and not link[4]
        and 1 <= len(link[6]) <= 8,
        "unsupported catch-up link",
    )
    check(
        link[0] == point(a.frames[slot - 1]) and link[1] == point(a.frames[slot + 14]),
        "wrong E or P",
    )
    ancestry(link[2], a, old, slot)
    rows = a.rows[native.FIRST + slot // 288]
    check(
        len(rows) == seats and all(r[1] and not r[2] and r[-1] > 0 for r in rows),
        "unexpected roster",
    )
    total = sum(r[-1] for r in rows)
    return rows, {"w": total, "x": total, "f": 0}


def _replay(link, a, slot, old):
    rows, totals = _validate(link, a, slot, old)
    seats = len(rows)
    ffg, prior, late, groups, eligible, seed = _parent(link, a, slot, rows, totals)
    state = link[0][1]
    t = slot // 8 + 2
    parent = describe(a.frames[slot + 14])[1]
    target = describe(a.frames[slot + 15])[1]
    current = 0
    steps = []
    for i, frame in enumerate(link[6]):
        at = 8 * t + i
        check(frame == a.frames[at - 1], "different signed frame")
        real, root, _, predecessor = describe(frame)
        primary = proposer(t, i, rows, eligible, state[0], state[1], seed)
        check(
            real == at
            and predecessor == parent
            and frame[1][11:14] == state[11:14]
            and frame[0][92:124] == rows[primary][3],
            "wrong parent, roster or proposer",
        )
        vote = grouped(frame[0], at, seats)
        check(
            vote[8:40] == parent and vote[120:152] == state[11],
            "wrong duty head or roster",
        )
        previous = i == 0
        ffg, seen = include(
            ffg,
            prior if previous else current,
            late if previous else groups[i - 1],
            rows,
            previous=previous,
            source=(num(vote[40:48]), vote[48:80]),
            target=(num(vote[80:88]), vote[88:120]),
            expected=ffg.current if previous else (t, target),
        )
        if previous:
            prior = seen
        else:
            current = seen
        header = state_of(frame)
        check(
            Finality.read(opened(a, at, header, 0x0C1A)) == ffg
            and prior == (1 << seats) - 1
            and native.mask(opened(a, at, header, 0x0C19, t - 1), seats) == prior
            and ffg.previous_weight == totals["x"]
            and ffg.current_weight == weight(current, rows)
            and current.bit_count() == i * native.width(seats),
            "wrong realized Finality or first credit",
        )
        if previous:
            # T's checkpoint and first participation do not exist until T+1.
            opened(a, at, header, 0x0C18, t, absent=True)
            opened(a, at, header, 0x0C19, t, absent=True)
        else:
            check(
                opened(a, at, header, 0x0C18, t) == target
                and native.mask(opened(a, at, header, 0x0C19, t), seats) == current,
                "wrong current checkpoint or duty mask",
            )
        parent = root
        steps.append(
            {
                "slot": at,
                "duty": at - 1,
                "primary": primary,
                "current": hex(current),
                "weight": ffg.current_weight,
            }
        )
        if justified(ffg.current_weight, totals):
            proofs = list(link[5])
            proofs[8] = a.paths[at]["0x0c1a"]
            short = (*link[:5], proofs, link[6][: i + 1])
            return short, steps
    raise ValueError("insufficient same-day support")


def shorten(link, loaded):
    """Return (warm link, terminal offset from T, credited current weight).

    No read of a later signed frame or its terminal proof is needed. The
    predecessor must follow the standard V31 one-publication catch-up path.
    """
    slot = link[0][1][2]
    check(slot in PREVIOUS, "outside catch-up route")
    short, steps = _replay(link, loaded, slot, PREVIOUS[slot])
    return short, len(steps) - 1, steps[-1]["weight"]
