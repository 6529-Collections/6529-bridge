"""Single, old-side-only links for a fresh local Prague Lab."""

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h, hx
from reader.codec import check, num, u
from research.r20_native.replay import OBS, REMEMBERED, STATE, describe, start_pin
from tools.r19.compact import LINK
from tools.r19.native_relay import STATE as FIELDS
from tools.r19.sepolia import raw

NAME = "R20Compact"
SUPPORT = hx(
    keccak(b"Supported(uint64,bytes32,bytes32,uint64,uint64,uint64,uint64,uint64)")
)
ZERO = bytes(32)


def keys(t, window):
    def key(family, epoch):
        return hx(u(family, 2) + u(epoch))

    result = ["0x0c1a", key(0x0C18, t - 2), key(0x0C18, t - 1), key(0x0C19, t - 1)]
    result.extend(key(0x0C11, i) for i in range(t - 3, t))
    if window:
        result.extend(key(0x0C19, i) for i in range(t - 7, t - 3))
    return result


def evidence(link):
    return encode([LINK + "[]"], [[link]])


def deploy(lab, pin, initial):
    check(
        not lab.addresses
        and not lab.receipts
        and lab.rpc("eth_chainId") == hex(31337)
        and pin == start_pin(initial),
        "wrong replay setup",
    )
    lab.push("R20Body", "constructor")
    lab.push("R20Proofs", "constructor")
    lab.push(
        NAME,
        "constructor",
        pin,
        initial,
        lab.addresses["R20Body"],
        lab.addresses["R20Proofs"],
    )
    check(lab.call(NAME, "bootstrap") == pin, "different bootstrap")
    check(
        decode([STATE], lab.call(NAME, "latest"))[0][1] == initial[2], "wrong genesis"
    )


def submit(lab, link, seat=2, *, contract=NAME, version=21):
    check(
        (contract, version) in ((NAME, 21), ("R20Pair", 24)), "wrong compact verifier"
    )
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
        version,
    )
    expected = selected, t, last, state[11]
    check(len(payload) + 68 <= 125000, "oversize compact payload")
    reply, logs = lab.push(contract, "advance", payload, seat=seat, preview=3 - seat)
    check(
        decode([STATE], reply) == (selected,) and lab.call(contract, "latest") == reply,
        "different selected E",
    )
    (record,) = [log for log in logs if log["topics"][0] == REMEMBERED]
    opened = encode([OBS], [expected])
    check(
        record["topics"][1:] == [hx(e), hx(keccak(opened))]
        and raw(record["data"]) == opened
        and lab.call(contract, "observation", e) == keccak(opened),
        "different archive",
    )
    (endorsed,) = [log for log in logs if log["topics"][0] == SUPPORT]
    check(
        endorsed["topics"][1:] == [hx(u(t // 8, 32)), hx(target), hx(terminal)],
        "different support",
    )
    stop, weight, w, x, f = decode(["uint64"] * 5, raw(endorsed["data"]))
    check(
        last == t + 7 == stop
        and num(lab.call(contract, "supportedSlot")) == stop
        and 6 * weight > 2 * max(2 * x, w - f)
        and lab.call(contract, "observation", target) == ZERO,
        "wrong support or promoted T",
    )
    return expected, (weight, w, x, f)
