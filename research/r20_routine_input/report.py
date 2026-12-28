"""Screen native checkpoints and predict independent V35 observations offline."""

from finality.codec import hx
from reader.codec import check
from research.r20_early_input.report import claim
from research.r20_early_input.test_prefix import clip
from research.r20_large_input import source as native
from research.r20_native.replay import describe
from research.r20_wide_input.__main__ import fingerprint

from .prefix import ANCHOR, END, PER_DAY, START, routine_link

FIXES = (5736, 6024)


def schedules():
    regular = tuple(range(START, FIXES[-1] + 1, 24))
    routes = {
        "every24": regular,
        "every48": regular[1::2],
        "shift8": tuple(
            slot for fix in FIXES for slot in (*range(fix - 256, fix - 23, 24), fix)
        ),
        "shift16": tuple(
            slot for fix in FIXES for slot in (*range(fix - 248, fix - 23, 24), fix)
        ),
        "skip": tuple(e for e in regular if e not in (5496, 5784)),
        "sparse": (START, *FIXES),
        "idle": FIXES,
        "delayed": (5568, *FIXES),
    }
    return {k: (*row, END) for k, row in routes.items()}


def _screened(a, old, slot):
    prefix = clip(a, slot + 22)
    link, offset, credit = routine_link(prefix, old, slot, slot + 22)
    check(offset == 6, "unexpected first support")
    rows = a.rows[native.FIRST + slot // PER_DAY]
    predicted = claim(link, 35, credit, sum(row[-1] for row in rows))
    check(
        predicted["root"] == a.final[slot // 8][1]
        and predicted["last"] == hx(describe(a.frames[slot + 21])[1]),
        "unexpected selection",
    )
    return predicted


def _route(pairs, sequence):
    rows = [pairs[pair] for pair in sequence]
    return {
        "pairs": sequence,
        "historyHash": fingerprint(rows),
        "linkHash": fingerprint([r["digest"] for r in rows]),
        "tallyHash": fingerprint([r["tally"] for r in rows]),
        "claimHash": fingerprint([r["observed"] for r in rows]),
    }


def report(a):
    """Deduplicate identical ordered edges, never edges with different anchors."""
    pairs, routes, rejected = {}, {}, {}
    for name, slots in schedules().items():
        last = ANCHOR
        sequence = []
        for slot in slots:
            key = f"{last}-{slot}"
            if key not in pairs:
                pairs[key] = _screened(a, last, slot)
            sequence.append(key)
            last = slot
        routes[name] = _route(pairs, sequence)

    # Probe each aligned E as the first selection after that day's fix.
    for slot in range(START, END + 1, 8):
        old = slot // PER_DAY * PER_DAY - 24
        key = f"{old}-{slot}"
        if key in pairs:
            continue
        if slot % PER_DAY in (248, 256, 272, 280):
            reason = (
                "proof straddles fix" if slot % PER_DAY < 264 else "support crosses day"
            )
            try:
                _screened(a, old, slot)
            except ValueError as exc:
                check(str(exc) == reason, "different refusal")
                rejected[key] = reason
            else:
                raise ValueError("unsupported checkpoint admitted")
        else:
            pairs[key] = _screened(a, old, slot)
    by_slot = {}
    for entry in pairs.values():
        actual = {k: v for k, v in entry.items() if k != "digest"}
        check(by_slot.setdefault(entry["slot"], actual) == actual, "changed checkpoint")
    return {
        "version": 35,
        "pins": native.pins(len(a.rows[native.FIRST])),
        "anchor": {
            "slot": ANCHOR,
            "root": hx(describe(a.frames[ANCHOR - 1])[1]),
            "through": ANCHOR + 22,
        },
        "acceptedSlots": sorted(by_slot),
        "refused": rejected,
        "routes": routes,
        "pairs": pairs,
    }
