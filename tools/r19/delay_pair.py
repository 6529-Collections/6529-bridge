"""Build fixed operator examples from independently replayed stock prefixes."""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check

from . import clock_pair as base
from . import compact, delayed, native_relay
from .compact import read
from .sepolia import raw

# E -> C as observed locally at H, T's epoch, first qualifying H, heights of E, C and H.
CASES = {
    86: (87, 89, 91, 688, 695, 722),
    87: (90, 91, 93, 695, 714, 736),
    362: (363, 364, 365, 2531, 2539, 2555),
}
RECORDS = "ff24f85e1c9d65d64ba35c9897fff62ebcaf89763e1db5c4adf7253119ddac2c"
ROLLOVER_RECORDS = "b91295e70fa8d5a69dc174c007d8473b55e38e7ebb756d8e429b5b0aa8479795"
PREDECESSOR = base.FIXTURE.with_name("delay-predecessor-354.abi")
PREDECESSOR_SHA = "72293f189b6ef4799a124c1b5b068285d45052b40cf6624b0d664c487bb4800f"
ANCHOR = "3d8544c259ec373f89ef41d0590f121bb92147d3befffec866235b823f2078ff"


def predecessor():
    data = PREDECESSOR.read_bytes()
    check(sha256(data).hexdigest() == PREDECESSOR_SHA, "different predecessor")
    return data


def fixture(epoch):
    check(epoch in CASES, "unexpected trial")
    return base.FIXTURE.with_name(f"delay-pair-{epoch}.abi")


def parse(body, epoch):
    check(epoch in CASES, "unsupported delayed selection")
    c_epoch, t, h, height, current_height, terminal_height = CASES[epoch]
    start, anchor, proof, earlier, current, path = fields = decode(base.TYPES, body)
    check(
        encode(base.TYPES, fields) == body
        and native_relay.pin(start) == native_relay.STOCK_PIN
        and (
            keccak(encode([compact.POINT], [anchor])).hex() == ANCHOR
            if epoch == 362
            else anchor == (bytes(32), start[-1])
        ),
        "different stock origin",
    )
    e = base.local(earlier, start[-1][0], epoch)
    c = base.local(current, start[-1][0], c_epoch)
    check(
        (e.height, c.height) == (height, current_height)
        and 0 < c.native_ms - e.native_ms <= 720000
        and 0 < h * 8 * base.SLOT + base.T0 * 1000 - e.native_ms <= 1440000,
        "wrong observed lag",
    )
    base.continuity(e, c, path)
    (link,) = decode([delayed.LINK], proof)
    check(
        encode([delayed.LINK], [link]) == proof and native_relay.state(earlier[-576:].hex()) == link[0][1],
        "wrong claim",
    )
    frames = link[-1]
    check(
        frames
        and int.from_bytes(frames[0][0][44:52], "big") == t * 8
        and int.from_bytes(frames[-1][0][44:52], "big") == h * 8
        and int.from_bytes(frames[-1][0][52:60], "big") == terminal_height,
        "wrong delayed support",
    )
    return fields


def record(b, epoch):
    r = b.records[epoch]
    row = b.row(r["height"])
    data = (
        epoch.to_bytes(8, "big")
        + row["timeMs"].to_bytes(8, "big")
        + raw(r["root"])
        + raw(row["header"])
        + raw(row["state"])
    )
    check(sha256(data).digest() == raw(r["recordSha256"]), "different saved record")
    return data


def extract(rows, openings, epoch):
    digest, slot, size = (ROLLOVER_RECORDS, 2928, 2563) if epoch == 362 else (RECORDS, 900, 860)
    check(
        epoch in CASES and sha256((rows / "records.jsonl").read_bytes()).hexdigest() == digest,
        "different closed prefix",
    )
    summary = read(rows / "summary.json")
    check(
        summary["slot"] == slot
        and summary["height"] == size
        and summary["readPortMatched"]
        and summary["reopenedMemoryStoreMatched"],
        "wrong closed replay",
    )
    b = delayed.Builder(rows, openings)
    earlier, _, boundaries, _, _ = b.plan(epoch)
    terminal = boundaries[-1]
    c, target, h, height, current_height, terminal_height = CASES[epoch]
    current = b.records[c]
    check(
        earlier["height"] == height
        and current["height"] == current_height
        and boundaries[0]["epoch"] == target
        and terminal["epoch"] == h
        and current["seenAtHeight"] == terminal["height"] == terminal_height
        and terminal["finalizedEpoch"] == c
        and terminal["finalizedRoot"] == current["root"],
        "current record differs from native support",
    )
    old, installed = 0, set()
    if epoch == 362:
        check(b.payload(0, 354, set()) == predecessor(), "different handover proof")
        old, installed = 2477, {20746}
    body = encode(
        base.TYPES,
        [
            b.start,
            b.anchor(old),
            b.payload(old, epoch, installed),
            record(b, epoch),
            record(b, c),
            b.history(height, current_height),
        ],
    )
    parse(body, epoch)
    return body


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    parser.add_argument("openings", type=Path)
    parser.add_argument("epoch", type=int, choices=CASES)
    parser.add_argument("--output", type=Path)
    a = parser.parse_args()
    data = extract(a.rows, a.openings, a.epoch)
    if a.output:
        with a.output.open("xb") as f:
            f.write(data)
    else:
        check(fixture(a.epoch).read_bytes() == data, "different delayed pair")
    print(a.epoch, len(data), sha256(data).hexdigest())


if __name__ == "__main__":
    main()
