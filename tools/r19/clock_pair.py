"""Reproduce one earlier and one current locally finalized record from a compact export.

The input is a synthetic, locally checked archive. Its current tip may be much
later. This extracts the two records as they were when the first supporting
block became available. It does not choose the target of a running node.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from . import native_relay
from .compact import PACKAGE, pin, tag, word
from .compact_delivery import load_builder, published, screen, unchanged
from .sepolia import ROOT, raw
from .validator_window import parse_record

SLOT = native_relay.STOCK_SLOT_MS
DAY_SHA = bytes.fromhex("5c6fb5d9b882cfa9002173743ddc768e7b7ffb54426f8d3478001c47f0e63751")
HELPER = bytes.fromhex("91629e5c966cd64f0108628acf22e0464d9eb5172798bb9fdb36bf563601ea4e")
BOOTSTRAP = bytes.fromhex("d18034e9a174b62fd6a526229c0e95e2a6c238ff93b4107795ecb2cbc3ddada3")
EPOCH = 6
T0 = 20746 * 86400
TERMINAL = T0 + (EPOCH + 3) * 8 * SLOT // 1000
TYPES = PACKAGE + ["bytes", "bytes", "bytes"]
FIXTURE = ROOT / "fixtures/r19/compact/operator.abi"
EMPTY_START = FIXTURE.with_name("empty-start.json")
TURN_RECORDS = "273ab4f0e62c5509baea0b704598a229e0fdf5d7b2105d9c1f2661cb26f650c7"


def local(data, network, epoch, *, slot_ms=SLOT, allow_empty_start=False):
    """Match one observed local record on the pinned 18-day synthetic schedule."""
    per_day = native_relay.slots_per_day(slot_ms)
    block = parse_record(data, network)
    offset = epoch * 8 - block.slot
    check(block.epoch == epoch and block.rule == 1 + block.slot // per_day
          and 0 <= offset <= (7 if allow_empty_start else 0)
          and int.from_bytes(block.words[5], "big") == block.slot // 8
          and block.native_ms == T0 * 1000 + block.slot * slot_ms, "wrong local checkpoint")
    return block


def records(b, tip, epoch, *, archived=False):
    """At the first eligible H, select only the adjacent finalized pair supplied by native replay."""
    check(epoch in b.records and epoch + 1 in b.records, "missing finalized pair")
    earlier, current = (b.records[e] for e in (epoch, epoch + 1))
    check(screen(b, tip, earlier) is None, "no regular proof at target")
    terminal = b.row(current["seenAtHeight"])
    check(terminal["height"] <= tip["height"] and terminal["slot"] == 8 * (epoch + 3)
          and terminal["finalizedEpoch"] == epoch + 1 and terminal["finalizedRoot"] == current["root"]
          and current["seenAtSlot"] == terminal["slot"] and earlier["seenAtSlot"] == 8 * (epoch + 2),
          "different terminal finality")
    result = []
    for index, r in enumerate((earlier, current)):
        row = b.row(r["height"])
        if archived:
            # Older closed exports retained the digest, signed header and
            # state separately. Match the original digest from native replay.
            data = (r["epoch"].to_bytes(8, "big") + row["timeMs"].to_bytes(8, "big")
                    + raw(r["root"]) + raw(row["header"]) + raw(row["state"]))
        else:
            data = (b.data / "records" / f"{r['epoch']}.bin").read_bytes()
        check(sha256(data).digest() == raw(r["recordSha256"]), "wrong saved record")
        block = local(data, b.start[-1][0], epoch + index, slot_ms=b.slot_ms, allow_empty_start=index == 1)
        check((block.epoch, block.slot, block.height, block.root) ==
              (r["epoch"], r["slot"], r["height"], raw(r["root"]))
              and block.root == raw(row["root"]) and data[-576:] == raw(row["state"]),
              "record and block differ")
        result.append(data)
    witness = b.history(earlier["height"], current["height"])
    check(witness[34:66] == raw(earlier["root"]), "different successor parent")
    return result[0], result[1], witness


def extract(root):
    token = published(root)
    tip, b = load_builder(root, token, native_relay.STOCK_PIN, DAY_SHA, SLOT, None)
    pair = records(b, tip, EPOCH)
    proof, height = b.make(0, [EPOCH], set())
    check(height == b.records[EPOCH]["height"], "different link")
    body = encode(TYPES, [b.start, b.anchor(0), proof, *pair])
    unchanged(root, token)
    parse(body)
    return body


def empty_start(root, openings):
    """Reproduce only the local E→C continuity check across a missed boundary.

    The earlier gap on this branch prevents a direct relay from genesis.
    """
    from .compact import Builder
    check(sha256((root / "records.jsonl").read_bytes()).hexdigest() == TURN_RECORDS,
          "wrong closed history")
    b = Builder(root, openings)
    tip = json.loads((root / "summary.json").read_bytes())
    check(b.profile["name"] == "proofturn", "wrong branch")
    e, c, path = records(b, tip, 54, archived=True)
    earlier = local(e, b.start[-1][0], 54, slot_ms=b.slot_ms)
    current = local(c, b.start[-1][0], 55, slot_ms=b.slot_ms, allow_empty_start=True)
    check(current.slot == 439 and b.row(current.height + 1)["slot"] > 440, "expected empty boundary")
    continuity(earlier, current, path)
    obj = dict(earlier="0x" + e.hex(), current="0x" + c.hex(), path="0x" + path.hex())
    return (json.dumps(obj, indent=2) + "\n").encode("ascii")


def continuity(e, c, path):
    """Verify the successor leaf at zero-based index E.height under current finality."""
    check(e.network == c.network and 0 < e.height < c.height
          and c.native_ms > e.native_ms and e.root != c.root, "wrong record order")
    check(path[:2] == b"\x01\x01" and len(path) >= 167 and path[166] <= 64
          and len(path) == 167 + 32 * path[166] and path[34:66] == e.root, "wrong successor")
    index, width = e.height, c.height
    stamp = int.from_bytes(path[10:18], "big")
    count = int.from_bytes(path[162:166], "big")
    txs = path[130:162]
    check(e.native_ms < stamp <= c.native_ms, "wrong successor time")
    check(count or txs == tag("BodySection", word(0), word(0)), "wrong empty section")
    node = keccak(keccak(b"6529.TxHistoryLeaf.v2") + word(index + 1) + word(stamp)
                  + keccak(path[2:130]) + txs + word(count))
    pos = 167
    while width > 1:
        if index ^ 1 < width:
            check(pos + 32 <= len(path), "missing history sibling")
            sibling = path[pos:pos + 32]
            pos += 32
            node = tag("MerkleNode", sibling, node) if index % 2 else tag("MerkleNode", node, sibling)
        width = (width + 1) // 2
        index //= 2
    check(pos == len(path) and keccak(keccak(b"6529.TxHistory.v2") + word(c.height) + node) == c.words[16],
          "different local history")


def parse(body):
    start, initial, proof, earlier, current, path = fields = decode(TYPES, body)
    check(encode(TYPES, fields) == body and native_relay.pin(start) == native_relay.STOCK_PIN
          and initial == (bytes(32), start[-1]) and pin(start, initial, HELPER) == BOOTSTRAP,
          "wrong clock start")
    e = local(earlier, start[-1][0], EPOCH)
    c = local(current, start[-1][0], EPOCH + 1)
    check(c.native_ms - e.native_ms == 8 * SLOT, "wrong record lag")
    continuity(e, c, path)
    # The Validator verifies the local continuity proof independently.
    # The Ethereum verifier checks the separate genesis-to-E proof.
    return fields


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--turn-openings", type=Path, help="use the closed proofturn rows and these openings")
    cli.add_argument("--output", type=Path, help="new output path, otherwise compare with the saved fixture")
    args = cli.parse_args()
    if args.turn_openings is None:
        data, expected = extract(args.root), FIXTURE
    else:
        data, expected = empty_start(args.root, args.turn_openings), EMPTY_START
    if args.output:
        with args.output.open("xb") as f:
            f.write(data)
    else:
        check(expected.read_bytes() == data, "different operator fixture")
    print(len(data), sha256(data).hexdigest())


if __name__ == "__main__":
    main()
