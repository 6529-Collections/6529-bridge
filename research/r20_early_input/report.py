"""Independent expected V33 link digests and claims, without an EVM or signer."""

from eth_hash.auto import keccak

from finality.codec import hx
from reader.codec import check
from research.r20.model import commitment
from research.r20_compact.replay import evidence
from research.r20_compact.source import history, make_link
from research.r20_large_input import source as native
from research.r20_large_meter.evidence import point
from research.r20_native.replay import describe
from research.r20_reuse.outbound import state_of
from research.r20_wide_input.__main__ import fingerprint
from tools.r19.compact import justified

from .source import PREVIOUS, SLOTS, _replay, opened, shorten
from .votes import Finality


def original(a, slot, old):
    return make_link(native.CLOCK, a.rows, a.frames, a.paths, old, slot, installed=True)


def claim(link, version, weight, total):
    slot = link[0][1][2]
    state = link[0][1]
    # The selected E is not one of the support headers.
    root, state_root = point(link[0])
    t, target = describe(link[-1][0])[:2]
    terminal, support = describe(link[-1][-1])[:2]
    selected = (
        state[0],
        root,
        state_root,
        state[4],
        slot,
        state[2],
        state[3],
        state[1],
        state[16],
        state[11],
        target,
        version,
    )
    return {
        "slot": slot,
        "root": hx(root),
        "t": hx(target),
        "last": hx(support),
        "roster": hx(state[11]),
        "digest": hx(keccak(evidence(link))),
        "tally": [weight, total, total, 0],
        "observed": hx(commitment((selected, t, terminal, state[11]))),
    }


def legacy(link, loaded):
    """Check the old +7 terminal separately. It is not consulted by shorten."""
    slot = link[0][1][2]
    at = slot + 23
    expected = native.eligibility(link, loaded.rows)
    seats = len(loaded.rows[native.FIRST])
    end = state_of(loaded.frames[at - 1])
    raw = opened(loaded, at, end, 0x0C1A)
    ffg = Finality.read(raw)
    check(
        link[5][8] == loaded.paths[at]["0x0c1a"]
        and ffg.finalized == (slot // 8, describe(loaded.frames[slot - 1])[1])
        and ffg.current_weight == expected["stake"]
        and native.mask(opened(loaded, at, end, 0x0C19, at // 8), seats)
        == int(expected["current"], 16),
        "different legacy terminal",
    )
    return expected


def compare(a):
    short_history, original_history, checks = [], [], []
    authorized = a.initial[-1][11]
    for e in SLOTS:
        old = PREVIOUS[e]
        full = original(a, e, old)
        link, offset, credit = shorten(full, a)
        # The suffix and its proof can be cut off before the old last slot.
        prefix = (*full[:5], [*full[5][:8], None, *full[5][9:]], full[-1][: offset + 1])
        repeated, steps = _replay(prefix, a, e, old)
        check(link == repeated, "relied on data after the threshold")
        old_support = legacy(full, a)
        state = full[0][1]
        day = native.FIRST + e // 288
        rows = a.rows[day]
        total = sum(r[-1] for r in rows)
        old_weight = old_support["stake"]
        totals = {"w": total, "x": total, "f": 0}
        check(
            state[11] == authorized
            and offset == 6
            and all(not justified(s["weight"], totals) for s in steps[:-1])
            and justified(credit, totals)
            and justified(old_weight, totals)
            and [s["primary"] for s in steps] == old_support["primary"][: offset + 1]
            and link[5][8] == a.paths[e + 16 + offset]["0x0c1a"]
            and link[5][8] != full[5][8],
            "different authorization, timing or support",
        )
        if e != SLOTS[-1]:
            check(
                e % 288 == 264
                and state[13] == e + 24
                and state[12] == a.frames[e + 23][1][11],
                "different handover",
            )
        else:
            check(state[12:14] == (bytes(32), 0), "unexpected terminal change")
        expected = claim(link, 33, credit, total)
        check(expected["root"] == a.final[e // 8][1], "different application root")
        short_history.append(expected)
        original_history.append(claim(full, 31, old_weight, total))
        checks.append(
            {
                "from": old,
                "slot": e,
                "t": e + 16,
                "through": e + 16 + offset,
                "offset": offset,
                "authorized": hx(authorized),
                "next": hx(state[12]),
                "effectiveSlot": state[13],
                "weight5": steps[5]["weight"],
                "weight6": credit,
                "weight7": old_weight,
                "total": total,
                "eligible": old_support["eligible"],
                "seenAtLast": steps[-1]["current"],
                "seenAtOldLast": old_support["current"],
                "steps": steps,
                "proof8Keccak": hx(keccak(link[5][8])),
                "linkBytes": len(evidence(link)),
                "oldLinkBytes": len(evidence(full)),
            }
        )
        authorized = state[12]
    direct = history(a.frames, 0, SLOTS[-1])
    return {
        "pins": native.pins(len(a.rows[native.FIRST])),
        "version": 33,
        "checks": checks,
        "history": short_history,
        "originalV31": original_history,
        "historyHash": fingerprint(short_history),
        "originalHash": fingerprint(original_history),
        "linkHash": fingerprint([r["digest"] for r in short_history]),
        "tallyHash": fingerprint([r["tally"] for r in short_history]),
        "claimHash": fingerprint([r["observed"] for r in short_history]),
        "directProofKeccak": hx(keccak(direct)),
        "directProofBytes": len(direct),
        "directClaim": short_history[-1]["observed"],
    }
