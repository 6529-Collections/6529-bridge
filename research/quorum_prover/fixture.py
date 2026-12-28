"""Decode the registered 02b ABI fixtures independently of the Solidity consumer."""

from hashlib import sha256
from struct import pack, unpack_from

from eth_abi import decode

from .prepare import HERE, check

STATE = (
    "(bytes32,uint32,uint64,uint64,uint64,"
    + "bytes32," * 8
    + "uint64,bytes32,bytes32,bytes32)"
)
START = f"(bytes32,bytes32,bytes32,bytes32,bytes32[18],bytes,{STATE})"
ENTRY = "(bytes32,bool,bool,bytes32,bytes,bytes,uint64)"
FRAME = f"(bytes,{STATE},bytes,bytes,bytes[],(bytes32,bytes)[])"
PRIOR = f"({STATE},bytes32)"
SUFFIX = f"({STATE},uint32,bytes32,bytes,bytes,uint32,bytes,bytes)"
LINK = f"({PRIOR},{PRIOR},bytes32,bytes[4],bytes[],bytes32[],{SUFFIX}[])"


def fixture(name, digest):
    data = (HERE.parents[1] / "fixtures/r19/shs" / name).read_bytes()
    check(sha256(data).hexdigest() == digest, f"unexpected {name}")
    return data


def record(data, key, length):
    # Read an existing registration record. The bridge authenticates its path.
    check(
        data[:6] == bytes.fromhex("411400010001") and data[458] == 2,
        "registration proof",
    )
    head = pack(">I", len(key)) + key + pack(">BI", 1, length)
    check(data[499:].startswith(head), "record key or length")
    start = 499 + len(head)
    return data[start : start + length]


def tallies(proof):
    value = record(proof, bytes.fromhex("0c1a"), 149)
    check(value[:4] == bytes.fromhex("0c1a0001"), "finality version")
    return unpack_from(">QQ", value, 125)


def registered():
    prefix = fixture(
        "prefix-02.abi",
        "3ef527996ad968260c5d7a7aae64af41a3ac191fe6f1e00a8b7808e49ffdb91d",
    )
    _, _, roster, _ = decode([START, ENTRY + "[]", ENTRY + "[]", FRAME + "[]"], prefix)
    check(
        len(roster) == 6 and all(r[1] and not r[2] and r[-1] for r in roster),
        "roster profile",
    )
    weights = [r[-1] for r in roster]
    links = fixture(
        "links-02.abi",
        "0978c9d2631d01d9b6c37cff341f33af59b82d08bba7ad8eb4941c579b0647bd",
    )
    starts, ends, rows = decode(["uint64[]", "uint64[]", "bytes[]"], links)
    check((starts[1], ends[1]) == (264, 37), "anchor or epoch")
    ((selected, parent, _, _, proofs, _, frames),) = decode([LINK], rows[1])
    check(selected[0][2] == 296 and parent[0][2] == 311, "checkpoint heights")
    check(len(frames) == 9 and not frames[0][6], "unexpected boundary duty")
    masks = []
    for i in range(2):
        value = record(proofs[1 + i], pack(">HQ", 0xC19, 37 + i), 9)
        check(value[:8] == bytes.fromhex("0c19000100000001"), "participation version")
        masks.append(value[8])
    timely = late = 0
    for i, frame in enumerate(frames):
        check(frame[0][2] == 312 + i, "suffix gap")
        if frame[6]:
            voter = frame[5]
            check(
                voter < 6 and not (timely & (1 << voter)), "unknown or repeated voter"
            )
            if i == 8:
                late = 1 << voter
            else:
                timely |= 1 << voter
    totals = [*tallies(proofs[0]), tallies(frames[7][-1])[1], tallies(frames[8][-1])[0]]
    return weights + [sum(weights), sum(weights), 0, *masks, timely, late, *totals]


def sample(weights, prior, seen, timely, late):
    """Build an arithmetic control from a separate synthetic roster."""

    def total(mask):
        return sum(w for i, w in enumerate(weights) if (mask >> i) & 1)

    return [
        *weights,
        sum(weights),
        sum(weights),
        0,
        prior,
        seen,
        timely,
        late,
        total(prior),
        total(seen),
        total(timely),
        total(timely) + total(late),
    ]
