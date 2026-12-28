"""Sealed old handover, late endorsement and delayed realization for a fresh local Prague Lab."""

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h, hx
from reader.codec import check, num, u
from research.r20_compact.replay import keys
from research.r20_compact.source import history, point
from research.r20_late.replay import LATE, SUPPORT, ZERO, evidence
from research.r20_late.replay import make_link as earlier
from research.r20_native.replay import OBS, REMEMBERED, STATE, describe, start_pin
from tools.r19.native_relay import STATE as FIELDS
from tools.r19.sepolia import raw

NAME = "R20Delayed"


def make_link(
    clock, lists, frames, openings, old_height, selected_height, *, installed=False
):
    if selected_height != 312:
        return earlier(
            clock,
            lists,
            frames,
            openings,
            old_height,
            selected_height,
            installed=installed,
        )
    check(old_height in (264, 304) and len(frames) >= 343, "wrong interval")
    suffix = frames[335:343]
    check(
        all(describe(f)[0] == i for i, f in enumerate(suffix, 336)),
        "missing signed suffix",
    )
    proofs = [openings[335][k] for k in keys(42, False)]
    proofs.extend(
        (
            openings[336]["0x0c1a"],
            openings[343]["0x0c1a"],
            openings[335][hx(u(0x0C19, 2) + u(40))],
        )
    )
    proofs.extend(history(frames, start, 335) for start in (312, 320, 328))
    active = [] if installed or old_height == 304 else lists[clock.first_day + 1]
    return (
        point(frames[311]),
        point(frames[334]),
        history(frames, old_height, 312),
        active,
        [],
        proofs,
        suffix,
    )


def deploy(lab, pin, initial):
    check(
        not lab.addresses
        and not lab.receipts
        and lab.rpc("eth_chainId") == hex(31337)
        and pin == start_pin(initial),
        "wrong replay setup",
    )
    lab.push("R20Body", "constructor")
    lab.push("DelayedProofs", "constructor")
    lab.push(
        NAME,
        "constructor",
        pin,
        initial,
        lab.addresses["R20Body"],
        lab.addresses["DelayedProofs"],
    )
    check(lab.call(NAME, "bootstrap") == pin, "different bootstrap")
    check(
        decode([STATE], lab.call(NAME, "latest"))[0][1] == initial[2], "wrong genesis"
    )


def submit(lab, link, seat=2):
    payload = evidence(link)
    fields_hash, state = link[0]
    state_root = keccak(encode(["bytes32", FIELDS], [keccak(b"6529.State.v2"), state]))
    e = h("BlockRoot.v1", 1, state_root, fields_hash)
    t, target = describe(link[-1][0])[:2]
    last, terminal = describe(link[-1][-1])[:2]
    selected = (
        state[0],
        e,
        state_root,
        state[4],
        state[4] * 8,
        state[2],
        state[3],
        state[1],
        state[-1],
        state[11],
        target,
        23,
    )
    expected = selected, t, last, state[11]
    check(len(payload) + 68 <= 125000, "oversize compact payload")
    reply, logs = lab.push(NAME, "advance", payload, seat=seat, preview=3 - seat)
    check(
        decode([STATE], reply) == (selected,) and lab.call(NAME, "latest") == reply,
        "different selected E",
    )
    (record,) = [log for log in logs if log["topics"][0] == REMEMBERED]
    opened = encode([OBS], [expected])
    check(
        record["topics"][1:] == [hx(e), hx(keccak(opened))]
        and raw(record["data"]) == opened
        and lab.call(NAME, "observation", e) == keccak(opened),
        "different archive",
    )
    (endorsed,) = [log for log in logs if log["topics"][0] == SUPPORT]
    check(
        endorsed["topics"][1:] == [hx(u(t // 8, 32)), hx(target), hx(terminal)],
        "different support",
    )
    stop, weight, w, x, f = decode(["uint64"] * 5, raw(endorsed["data"]))
    check(
        last == t + (8 if t == 320 else 7) == stop
        and num(lab.call(NAME, "supportedSlot")) == stop
        and 6 * weight > 2 * max(2 * x, w - f)
        and lab.call(NAME, "observation", target) == ZERO,
        "wrong support or promoted T",
    )
    late = [log for log in logs if log["topics"][0] == LATE]
    if t == 320:
        (item,) = late
        actual = decode(
            ["uint64", "uint32", "uint64", "uint64", "uint64"], raw(item["data"])
        )
        check(
            item["topics"][1:] == [hx(target)]
            and actual == (327, 8, 70000, 70000, 88500)
            and weight == 88500,
            "wrong late credit",
        )
    else:
        check(not late, "unexpected late vote")
    return expected, (weight, w, x, f)
