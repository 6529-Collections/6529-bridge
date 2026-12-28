"""Drive 17 daily handovers with signed bytes from an independent maintenance CLI."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.day_one import report, totals
from research.r20.model import START, ZERO
from research.r20_compact.replay import evidence, keys
from research.r20_compact.source import make_link
from research.r20_native.build import Clock
from research.r20_native.replay import describe
from tools.r19.compact import Builder, read, wire
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab

from .build import build
from .replay import NAME, deploy
from .walk import Walk

PIN = bytes.fromhex("9e6c02434ef6cb98338e99a47d4a6f7e23471ee19055fbda4acad31ea1e61782")
CLOCK = Clock(20746, 300000, tuple((i + 1, i * 288) for i in range(18)), 18)
EPOCHS = sorted((*range(33, 613, 36), 237, 613))
POINT = 1895
END = 4911
LAST = 4930
HISTORY = "72f8dd65f4a18aa8025b6d359a704242c4c08703e6bb592f28489efbfc37f20a"


def stream(folder, end, tip, record):
    height = 0
    hasher = sha256()
    for name, until in [("pages.jsonl", end), ("support.jsonl", tip)]:
        for raw_line in (folder / name).read_bytes().splitlines():
            item = json.loads(raw_line)
            check(
                set(item) == {"record", "tip_height", "tip_root", "blocks"}
                and item["record"] == record
                and item["tip_height"] == tip
                and 1 <= len(item["blocks"]) <= 16
                and height + len(item["blocks"]) <= until,
                "invalid selected page",
            )
            for encoded in item["blocks"]:
                value = raw(encoded)
                height += 1
                hasher.update(len(value).to_bytes(8, "big"))
                hasher.update(value)
                yield height, value, item["tip_root"]
        check(height == until, "truncated history")
    check(height == LAST and hasher.hexdigest() == HISTORY, "different signed history")


def load_export(data, paths, folder):
    b = Builder(data, paths)
    check(
        wire.pin(b.start) == PIN and len(b.lists) == 18 and len(b.records) == 613,
        "unexpected bootstrap",
    )
    anchor = b.records[614]
    final = read(folder / "record.json")["record"]
    check(
        sha256(raw(final)).hexdigest() == anchor["recordSha256"]
        and anchor["height"] == END,
        "final record mismatch",
    )
    frames = []
    last = ZERO
    previous = b.start[2]
    tip = b.row(LAST)["root"]
    for h, block, head in stream(folder, END, LAST, final):
        row = b.row(h)
        metadata = wire.frame(row)
        check(
            row["height"] == h and block == metadata[0] and head == tip,
            "unexpected export bytes",
        )
        frame = (block, *metadata[1:])
        slot, root, _, parent = describe(frame)
        check(
            slot == row["slot"] and root == raw(row["root"]) and parent == previous,
            "different root or parent",
        )
        previous = root
        frames.append(frame)
        if h == END:
            last = root
    check(last == raw(anchor["root"]) and previous == raw(tip), "wrong endpoint")
    by_slot = {}
    for e in EPOCHS:
        t = e + 2
        at = b.records[e]["height"]
        for offset, label, wanted in [
            (15, f"p{t}", keys(t, b.records[e]["rule"] >= 3)),
            (16, str(t), ["0x0c1a"]),
            (23, f"p{t + 1}", ["0x0c1a"]),
        ]:
            saved = read(paths / (label + ".json"))
            row = b.row(at + offset)
            check(
                saved["root"] == row["root"]
                and saved["height"] == at + offset
                and row["slot"] == 8 * e + offset
                and all(k in saved["proofs"] for k in wanted),
                "different signed opening",
            )
            by_slot[row["slot"]] = saved["proofs"]
    loaded = (
        CLOCK,
        PIN,
        b.start,
        {day: wire.entries(lst) for day, lst in b.lists.items()},
        frames,
        by_slot,
    )
    return b, loaded


class Readers:
    """The two existing reader contracts use different file and contract names."""

    def __init__(self, path):
        self.path = path

    def __truediv__(self, source):
        check(
            source
            in (
                "StateFacts.sol",
                "NativeHistoryReader.sol",
                "NativeTransactionReader.sol",
            ),
            "reader",
        )
        return self.path / source.replace("Reader.sol", ".sol")


def check_application(lab, b, folder, fields):
    keys_at = read(folder / "proofs.json")
    record = raw(keys_at["record"])
    expected = raw(b.records[237]["root"])
    check(
        sha256(record).hexdigest() == b.records[237]["recordSha256"]
        and record[16:48] == expected,
        "wrong record",
    )
    paths = keys_at["proofs"]
    check(len(paths) == 4 and all(p["member"] for p in paths), "need four paths")
    _, binding, person, total = paths
    wallet, principal = raw(binding["key"])[2:], raw(person["key"])[2:]
    check(
        len(wallet) == 20
        and len(principal) == 32
        and raw(total["key"]) == bytes.fromhex("070401") + principal + b"\x02" + ZERO,
        "wrong subject",
    )
    proofs = [raw(x["stateProof"]) for x in paths]
    fact = lab.call("StateFacts", "identity", expected, wallet, proofs[1:3])
    check(decode(["bytes32", "bool"], fact) == (principal, True), "identity")
    score = lab.call("StateFacts", "rating", expected, principal, 2, ZERO, proofs[3])
    check(decode(["int128", "uint64", "bool"], score) == (36, 1, True), "rating")
    line = read(folder / "generated-1847.json")
    height = line["height"]
    check(
        height == 1847
        and line["endHeight"] == POINT
        and raw(line["endRoot"]) == expected,
        "earlier request",
    )
    hist = wire.frame(b.row(height))
    slot, root, state, _ = describe(hist)
    check(root == raw(line["root"]), "earlier root")
    f = hist[1]
    prior = (f[0], root, state, f[4], slot, height, f[3], f[1], f[-1], f[11], ZERO, 0)
    answer = lab.call(
        "NativeHistoryReader", "verify", prior, fields, raw(line["ancestry"])
    )
    check(decode(["bool"], answer) == (True,), "ancestry")
    claim = read(folder / "generated-1867.json")
    tx = claim["transaction"]
    check(
        claim["height"] == 1867
        and claim["endHeight"] == POINT
        and raw(claim["endRoot"]) == expected
        and tx["index"] == 0
        and tx["proof"].startswith("0x0102"),
        "wrong transaction request",
    )
    inclusion = lab.call(
        "NativeTransactionReader",
        "transaction",
        fields,
        raw(claim["ancestry"]),
        raw(tx["header"]),
        0,
        raw(tx["id"]),
        raw(tx["proof"]),
    )
    result = decode(
        [
            "uint64",
            "bytes32",
            "bytes32",
            "bool",
            "uint16",
            "uint32",
            "uint128",
            "uint64",
        ],
        inclusion,
    )
    index_tx = b.row(1867)["txs"][0]
    check(
        tx["id"] == index_tx["id"]
        and result
        == (
            1867,
            raw(b.row(1867)["root"]),
            keccak(raw(index_tx["signatures"])),
            False,
            0,
            0,
            0,
            0,
        ),
        "wrong inclusion or result",
    )
    mixed = read(folder / "mixed.json")
    absent, confirmed = mixed["proofs"]
    absent_key = bytes.fromhex("0102") + bytes(20)
    check(
        mixed["record"] == keys_at["record"]
        and confirmed == total
        and absent["member"] is False
        and raw(absent["key"]) == absent_key,
        "unmatched absence",
    )
    empty = lab.call(
        "StateFacts", "value", expected, absent_key, raw(absent["stateProof"])
    )
    check(
        decode(["bool", "bytes"], empty) == (False, b""),
        "absence was not authenticated",
    )
    return {
        "height": POINT,
        "root": hx(expected),
        "score": 36,
        "raters": 1,
        "active": True,
        "absentBinding": hx(absent_key),
        "ancestor": height,
        "transaction": tx["id"],
        "inclusionHeight": 1867,
        "result": None,
        "calldataSource": "local CLI",
    }


def exercise(data, material, folder, endpoint, out, readers):
    b, loaded = load_export(data, material, folder)
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, out)
        deploy(lab, PIN, b.start)
        lab.out = Readers(readers)
        for name in ("StateFacts", "NativeHistoryReader", "NativeTransactionReader"):
            lab.push(name, "constructor", lab.addresses[NAME], PIN)
        walker = Walk(lab, loaded)
        # The second day's genuine evidence cannot authorize that day itself.
        _, _, _, lists, frames, openings = loaded
        cold = make_link(CLOCK, lists, frames, openings, 0, b.records[69]["height"])
        before = lab.call(NAME, "latest")
        lab.push(NAME, "advance", evidence(cold), seat=2, refused="BadRoster()")
        check(
            before == lab.call(NAME, "latest")
            and lab.call(NAME, "authorized", 20747) == ZERO,
            "cold second day",
        )
        applied = None
        for i, e in enumerate(EPOCHS):
            slot = e * 8
            record = b.records[e]
            day = b.row(record["height"])["day"]
            next_day = day + 1
            if slot % 288 == 264:
                check(
                    lab.call(NAME, "authorized", next_day) == ZERO,
                    "new authority arrived early",
                )
            link = walker.build(slot)
            seat = 1 + i % 2
            sample, support = walker.submit(link, seat)
            h = sample[0][5]
            check(
                (
                    record["height"],
                    record["slot"],
                    record["root"],
                    record["seenAtHeight"],
                    record["seenAtSlot"],
                )
                == (h, slot, hx(sample[0][1]), h + 16, slot + 16),
                "different native finalization",
            )
            check(
                support[0] == b.row(h + 23)["currTargetWeight"],
                "different native weight",
            )
            if slot % 288 == 264:
                check(
                    lab.call(NAME, "authorized", next_day)
                    == raw(b.lists[next_day]["root"]),
                    "next list",
                )
            if e == 237:
                applied = check_application(lab, b, endpoint, loaded[4][h - 1][1])
            if i in (0, len(EPOCHS) - 1):
                before = lab.call(NAME, "latest")
                lab.push(
                    NAME,
                    "advance",
                    evidence(link),
                    seat=3 - seat,
                    refused="BadSequence()",
                )
                check(before == lab.call(NAME, "latest"), "duplicate")
            print(e, h, support[0], flush=True)
        check(applied and walker.old == 4903, "incomplete sequence")
        # The last read is locally final. There are only three blocks after T.
        # A different initial checkpoint cannot supply the four missing frames.
        check(
            END + 23 - LAST == 4
            and lab.call(NAME, "observation", raw(b.records[614]["root"])) == ZERO,
            "premature terminal",
        )
        rows = report(lab)
        return dict(
            bootstrap=hx(PIN),
            signedBlocks=LAST,
            rawDigest=HISTORY,
            cliFinalized=END,
            lastAccepted=walker.old,
            observations=walker.published,
            application=applied,
            delivered=totals(
                [
                    x
                    for x in lab.receipts
                    if x["accepted"] and x["action"] == NAME + ".advance"
                ]
            ),
            **rows,
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "material", "pages", "endpoint", "out", "readers", "receipt"):
        p.add_argument(name, type=Path)
    p.add_argument("--compile", action="store_true")
    a = p.parse_args()
    out = build(a.out, CLOCK, PIN) if a.compile else a.out
    result = exercise(a.data, a.material, a.pages, a.endpoint, out, a.readers)
    with a.receipt.open("x", encoding="utf8", newline="\n") as f:
        f.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(result["delivered"], sha256(a.receipt.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
