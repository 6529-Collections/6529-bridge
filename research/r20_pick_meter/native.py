"""Check the precise early seven-frame native profile from each full packet."""

from eth_abi import encode
from eth_hash.auto import keccak

from identity.verify import member
from research.r20_compact.replay import keys
from research.r20_early_input.source import grouped, proposer
from research.r20_early_input.votes import Finality, include, positions, weight
from research.r20_early_meter.evidence import opened
from research.r20_large_input.source import committee, mask
from research.r20_large_meter.evidence import FIELDS, describe, hx, point, registry
from research.r20_large_meter.meter import check, m
from research.r20_progress_meter.evidence import FIRST, arguments, tables
from tools.r19.population import entry, roster


def directories(case, frames, bills):
    """Match the roster heap to both public calldata and the installed code pages."""
    base = tables(case, frames, bills) if bills is not None else {}
    result = {}
    pages = []
    rows = {}
    for r, body in frames:
        if not r["accepted"] or r["contract"]:
            continue
        fn = r["action"].split(".")[-1]
        args = arguments(fn, body)
        if fn == "stage":
            pages.append(args[0])
        elif fn == "register":
            book = registry(pages, *args, case.seats)
        elif fn in ("install", "reuse"):
            day = FIRST + len(rows)
            weights = args[-1]
            check(len(weights) == 9 * case.seats, "weight count")
            packed = b"".join(k + weights[9*i:9*i+9] for i, k in enumerate(book))
            native = roster(day, packed)
            if bills is not None:
                installed, data = base[day]
                check(data == weights and installed.root == native.root, "installed code")
            result[day] = native, weights
            entries = [entry(native.row(i)) for i in range(case.seats)]
            rows[day] = [(a, f == 2, f == 1, k, w) for k, a, w, f in entries]
    check(len(result) == 22, "daily count")
    return result, rows


def replay(link, day, by_day, step):
    """These fixtures include all eight prior groups and support after six new ones."""
    rows = by_day[day]
    n = len(rows)
    check(n in (256, 1024) and all(r[1] and not r[2] and r[-1] > 0 for r in rows),
          "dense active roster")
    e, p, _, _, _, proofs, signed = link
    root = point(e)[0]
    state, network, version = e[1], e[1][0], e[1][1]
    t = state[4] + 2
    encoded = encode(["bytes32", FIELDS], [keccak(b"6529.State.v2"), p[1]])
    words = [encoded[i:i+32] for i in range(0, len(encoded), 32)]
    check(len(signed) == 7 and p[1][2] == t * 8 - 1 and p[1][0] == network, "parent")
    openings = [
        member(hx(proof), p[0], words, m.raw(key))
        for key, proof in zip(keys(t, version >= 3), proofs[:7] + proofs[9:], strict=True)
    ]
    final, selected, prior, encoded_mask, mix_old, mix, current_mix, *lookback = openings
    check(selected == root and all(len(x) == 32 for x in (prior, mix_old, mix, current_mix)),
          "roots and mixes")
    full = (1 << n) - 1
    previous = mask(encoded_mask, n)
    last = committee(network, t - 1, mix_old, n)[-1]
    groups = committee(network, t, mix, n)
    ffg = Finality.read(final)
    earned, w, x, f = step["tally"]
    check(previous == full ^ positions(last, n) and weight(previous, rows) == ffg.current_weight
          and ffg.previous_weight == x == w and not f and ffg.current == (t - 2, root)
          and ffg.finalized[0] < t - 2, "pre-boundary participation")
    seen = set()
    for epoch, packed in enumerate(lookback, t - 7):
        check(mask(packed, n) == full, "lookback")
        seen.update(r[3] for r in by_day[FIRST + epoch // 36])
    eligible = sum(1 << i for i, r in enumerate(rows) if r[3] in seen)
    ffg = ffg.enter(t, version, root, prior, {"w": w, "x": x, "f": f})
    check(ffg.finalized == (t - 2, root) and ffg.current == (t - 1, prior), "realization")
    parent = point(p)[0]
    target = describe(signed[0])[1]
    fresh = 0
    totals, primaries = [], []
    for i, frame in enumerate(signed):
        at, actual, _, predecessor = describe(frame)
        primary = proposer(t, i, rows, eligible, network, version, mix)
        check(at == t * 8 + i and predecessor == parent and frame[1][11:14] == state[11:14]
              and frame[0][92:124] == rows[primary][3], "branch and primary")
        primaries.append(primary)
        vote = grouped(frame[0], at, n)
        check(vote[8:40] == parent and vote[120:152] == state[11], "vote head and roster")
        ffg, marked = include(
            ffg, previous if i == 0 else fresh, last if i == 0 else groups[i-1], rows,
            previous=i == 0, source=(int.from_bytes(vote[40:48], "big"), vote[48:80]),
            target=(int.from_bytes(vote[80:88], "big"), vote[88:120]),
            expected=ffg.current if i == 0 else (t, target),
        )
        if i == 0:
            previous = marked
            check(ffg == opened(frame, proofs[7]), "target Finality")
        else:
            fresh = marked
        check(previous == full and ffg.previous_weight == x and fresh.bit_count() == i * n // 8
              and ffg.current_weight == weight(fresh, rows), "vote participation")
        totals.append(ffg.current_weight)
        parent = actual
    check(ffg == opened(signed[-1], proofs[8]) and totals[-1] == earned
          and 6 * totals[-2] <= 2 * max(2 * x, w - f) < 6 * earned, "first support")
    return target, parent, totals, primaries
