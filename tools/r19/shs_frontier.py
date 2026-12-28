"""Open proofnic's accepted height-287 history and encode its frontier.

The input is the independently replayed BLS prefix from shs_prefix. The
output is abi.encode(uint64 height, bytes32 history, bytes32[] peaks), with
the largest occupied subtree first. Optional suffix checking compares the
native trial's idle-block commitments only. Finality and signatures remain
the responsibility of the consensus verifier.
"""

import argparse
from hashlib import sha256
from pathlib import Path
from struct import pack

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import check, h, hx, number, raw, root
from reader.codec import parse
from . import native_relay as wire
from .shs_fixture import REGISTERED_HEAD
from .shs_prefix import ANCHOR, HEAD, LAYOUT, save


PREFIX = Path(__file__).resolve().parents[2] / "fixtures/r19/shs/prefix.abi"
PREFIX_SHA = "1347ecc8cf5b4313d4d1219dae38976f641b8ecf8d5fd94a875923e3d0d829f6"
SUFFIX_SHA = "892106e730185abaa0ef91647db43c2a716e3b10970abbb42959fa2d27041ea1"
REGISTERED_ANCHOR = raw("0x1328754154a63c427ca7858ac5c655fb7a367c5fc7b835c0822b205aa3cb2e9c")
REGISTERED_PREFIX_SHA = "3ef527996ad968260c5d7a7aae64af41a3ac191fe6f1e00a8b7808e49ffdb91d"
REGISTERED_SUFFIX_SHA = "e0fff55a545a4287d25ab4de064693927a0dcd908a2e4f15bbd030bbe911db16"
FRONTIER = ["uint64", "bytes32", "bytes32[]"]
EMPTY = root("BodySection.v1", [])


def append(peaks, height, context):
    time = 20746 * 86400000 + height * 300000
    day = 20746 + height // 288
    clock = pack(">QQQII", height, time, height // 8, day, day - 20745)
    check(len(context) == 128 and context[:32] == clock, "wrong history clock")
    check(len(peaks) == (height - 1).bit_count(), "wrong peak count")
    leaf = h("TxHistoryLeaf.v2", height, time, keccak(context), EMPTY, 0)
    remaining = height - 1
    while remaining & 1:
        leaf = h("MerkleNode.v1", peaks.pop(), leaf)
        remaining >>= 1
    peaks.append(leaf)
    top = peaks[-1]
    for left in reversed(peaks[:-1]):
        top = h("MerkleNode.v1", left, top)
    return h("TxHistory.v2", height, top)


def idle_context(body):
    check(len(body) >= 146 and body[:4] == bytes.fromhex("41020001"), "wrong body")
    sections = number(body[4:8])
    check(1 <= sections <= 5 and body[8:18] == bytes.fromhex("00010000000100000080"), "wrong context")
    pos, previous = 146, 1
    for _ in range(1, sections):
        check(pos + 6 <= len(body), "short section")
        kind, count = number(body[pos:pos+2]), number(body[pos+2:pos+6])
        check(previous < kind < 6 and 0 < count <= len(body) // 4, "expected idle block")
        previous = kind
        pos += 6
        for _ in range(count):
            size = number(body[pos:pos+4])
            pos += 4 + size
            check(size and pos <= len(body), "short item")
    check(pos == len(body), "trailing bytes")
    return body[18:146]


def frontier(accepted, data, *, registered=False):
    anchor, head, digest = (REGISTERED_ANCHOR, REGISTERED_HEAD, REGISTERED_PREFIX_SHA) if registered else (ANCHOR, HEAD, PREFIX_SHA)
    check(accepted["prefixAbiSha256"] == sha256(data).hexdigest() == digest, "different BLS prefix")
    start, _, _, frames = decode(LAYOUT, data)
    check(wire.pin(start) == anchor == raw(accepted["bootstrap"]) and len(frames) == 287, "wrong anchor")
    check(raw(accepted["network"]) == start[6][0] and raw(accepted["activation"]) == start[1]
          and raw(accepted["scheduleRoot"]) == start[4][-1], "different network or schedule")
    check((accepted["firstDay"], accepted["slotsPerDay"], accepted["slotsPerEpoch"]) == (20746, 288, 8),
          "different prefix clock")
    parent = accepted["parent"]
    check(parent["height"] == parent["slot"] == 287 and accepted["cutoverSlot"] == 288, "wrong cutover")
    check(raw(parent["root"]) == head and raw(accepted["genesis"]) == start[2], "wrong parent")
    archive, peaks = sha256(), []
    for height, (block, state, _, _, _, txs) in enumerate(frames, 1):
        archive.update(pack(">Q", len(block)) + block)
        end = 422 + 25 * number(block[322:326])
        header = block[4:end]
        check(not txs and number(header[48:56]) == state[2] == height, "wrong prefix height or TXS")
        context = idle_context(block[end:])
        check(context[32:64] == header[56:88] and context[64:96] == header[88:120], "wrong context")
        history = append(peaks, height, context)
        preimage = encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), state])
        check(history == state[15] and keccak(preimage) == header[216:248], "prefix state mismatch")
    check(archive.hexdigest() == accepted["historySha256"], "wrong archive")
    check(header == raw(parent["header"], None) and context == raw(parent["context"], 128)
          and raw(parent["network"]) == state[0] and parent["timeMs"] == state[3] and parent["rule"] == state[1]
          and preimage == raw(parent["state"], 576) and header[216:248] == raw(parent["stateCommitment"]),
          "wrong accepted parent")
    return height, history, peaks


def native(height, peaks):
    return pack(">QI", height, len(peaks)) + b"".join(peaks)


def compare_suffix(start, data, *, registered=False):
    check(sha256(data).hexdigest() == (REGISTERED_SUFFIX_SHA if registered else SUFFIX_SHA), "unexpected trial suffix")
    suffix = parse(data)
    height, history, initial = start
    peaks = list(initial)
    check(native(height, peaks) == raw(suffix["prior_history_frontier"], None), "wrong prior frontier")
    rows = suffix["blocks"]
    check((suffix["first_slot"], suffix["last_slot"], len(rows)) == (288, 328, 41), "wrong suffix length")
    parent = REGISTERED_HEAD if registered else HEAD
    for row in rows:
        height += 1
        context = idle_context(raw(row["body"], None))
        check(row["height"] == row["slot"] == height and context == raw(row["context"], 128)
              and context[32:64] == parent == raw(row["parent"]), "different successor")
        history = append(peaks, height, context)
        check(history == raw(row["history"]) and native(height, peaks) == raw(row["history_frontier"], None),
              "suffix history mismatch")
        parent = raw(row["root"])
    return height, history


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("accepted", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--prefix", type=Path, default=PREFIX)
    parser.add_argument("--suffix", type=Path, help="also check every trial-01 history root and frontier")
    args = parser.parse_args()
    start = frontier(parse(args.accepted.read_bytes()), args.prefix.read_bytes())
    if args.suffix:
        last, digest = compare_suffix(start, args.suffix.read_bytes())
        print("checked suffix through", last, hx(digest))
    abi = encode(FRONTIER, start)
    save(args.output, abi)
    print("prefix", start[0], hx(start[1]), "peaks", len(start[2]), "ABI sha256", sha256(abi).hexdigest())
