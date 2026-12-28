"""Check packed stock prefixes, save a read-only index and reproduce ancestry openings."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.compact import Builder, hx, leaf, read, tag, word
from tools.r19.sepolia import raw

from . import Index, Pin
from .ce import block_root
from .prefix import compare

ROOT = Path(__file__).resolve().parents[2]


class EarlyWindow(Builder):
    """Run just the original history encoder over the dense exported early rows."""

    def __init__(self, rows):
        self.data = rows
        self.levels = []
        self.count = 0
        self.cache = {}


def early_window(directory, idx):
    reference = EarlyWindow(directory / "rows")
    height = idx.at_or_before(min(idx.pin.slot, 72))
    count = 0
    paths = sha256()
    for end in range(height, 0, -1):
        row = reference.row(end)
        check(row["raw"] == hx(idx.block(end)), "different initial row")
        for old in range(end):
            actual = idx.history_for(old, end, row["state"])
            check(actual == reference.history(old, end), "different initial opening")
            paths.update(actual)
            count += 1
    return {"throughHeight": height, "paths": count, "sha256": paths.hexdigest()}


def verify(path, parent, old, end, acc):
    """Walk the emitted bytes using the zero-based successor index."""
    check(
        path[:2] == b"\x01\x01"
        and len(path) == 167 + path[166] * 32
        and path[34:66] == parent
        and path[130:162] == tag("BodySection", word(0), word(0))
        and path[162:166] == bytes(4),
        "wrong opening",
    )
    node = leaf(
        {
            "height": old + 1,
            "timeMs": int.from_bytes(path[10:18], "big"),
            "context": hx(path[2:130]),
            "sections": [],
            "txs": [],
        }
    )
    i, width, pos = old, end, 167
    while width > 1:
        if (i ^ 1) < width:
            sibling = path[pos : pos + 32]
            check(len(sibling) == 32, "missing sibling")
            node = (
                tag("MerkleNode", sibling, node)
                if i % 2
                else tag("MerkleNode", node, sibling)
            )
            pos += 32
        i, width = i // 2, (width + 1) // 2
    check(
        pos == len(path)
        and keccak(keccak(b"6529.TxHistory.v2") + word(end) + node) == acc,
        "wrong computed history",
    )


def audit(directory, work, pins):
    start = perf_counter()
    idx = Index.open(directory, pins[-1], earlier=pins[:-1])
    built = perf_counter()
    path = work / "index.bin"
    digest = idx.save(path)
    saved = perf_counter()
    other = Index.load(directory, pins[-1], path, digest)
    loaded = perf_counter()
    # The day fix, another end-of-day choice and their parent/target witnesses.
    # Open only actual heights. A gap does not create a dummy block.
    slots = {idx.pin.slot}
    for day in (0, max(0, (idx.pin.slot - 1) // 2880 - 1)):
        for epoch in (2, 330, 354):
            e = day * 2880 + epoch * 8
            slots.update((e, e + 15, e + 16))
        slots.add((day + 1) * 2880)
    heights = sorted({idx.at_or_before(s) for s in slots if s <= idx.pin.slot} - {0})
    rows = []
    prior = {0: raw(idx.tip["genesisRoot"])}
    for end in heights:
        row = read(directory / "rows" / f"{end}.json")
        check(
            row["height"] == end
            and row["slot"] == idx.slot(end)
            and row["raw"] == hx(idx.block(end)),
            "wrong native row",
        )
        for old, parent in prior.items():
            opening = idx.history_for(old, end, row["state"])
            verify(opening, parent, old, end, raw(row["state"])[512:544])
            check(other.history(old, end) == opening, "different second reader")
            rows.append(
                {
                    "fromHeight": old,
                    "toHeight": end,
                    "endSlot": row["slot"],
                    "bytes": len(opening),
                    "pathSha256": sha256(opening).hexdigest(),
                }
            )
        prior[end] = block_root(idx.block(end))
        check(row["root"] == hx(prior[end]), "different signed header")
    return {
        "tipPins": {str(p.slot): p.tip_sha256 for p in pins},
        "height": idx.height,
        "slot": idx.pin.slot,
        "signedHistory": idx.tip["historySha256"],
        "blockBytes": idx.size,
        "indexSha256": digest,
        "indexBytes": path.stat().st_size,
        "earlyWindow": early_window(directory, other),
        "endHistoryRoot": hx(idx.root(idx.height)),
        "timingMs": {
            "open": round((built - start) * 1000, 3),
            "save": round((saved - built) * 1000, 3),
            "load": round((loaded - saved) * 1000, 3),
        },
        "paths": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--prefix", type=Path, help="sealed proofclock prefix-2928")
    inputs.add_argument("--archive", type=Path, help="sealed stock public directory")
    parser.add_argument("--profile", choices=("y", "z"), default="y")
    parser.add_argument(
        "--tip",
        metavar="SLOT=SHA256",
        action="append",
        default=[],
        help="independently pinned tip, earliest first",
    )
    args = parser.parse_args()
    check(bool(args.tip) == bool(args.archive), "use --tip with --archive")
    check(args.archive or args.profile == "y", "use --profile z only with an archive")
    pins = [
        Pin(int(slot), sha, args.profile)
        for slot, sha in (s.split("=", 1) for s in args.tip)
    ]
    work = args.work.resolve()
    check(
        not work.is_relative_to(ROOT) and not work.exists(),
        "fresh directory outside checkout required",
    )
    work.mkdir(parents=True)
    result = (
        compare(args.prefix, work) if args.prefix else audit(args.archive, work, pins)
    )
    (work / "result.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        f"height {result['height']}, slot {result['slot']}, {result['indexBytes']:,} index bytes, SHA256 {result['indexSha256']}"
    )


if __name__ == "__main__":
    main()
