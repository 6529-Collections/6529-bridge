"""Check byte-for-byte comparisons under independent archive pins."""

import argparse
from hashlib import sha256
from pathlib import Path

from reader.codec import check, parse
from research.r20_list import projection

from . import compare, day1, examples, verify


def summarize(t):
    c = compare(t)
    check(
        verify(t.key, c.v2, t.current.entries, t.expected, roster_ce=t.current.ce)
        == c.current,
        "different verified pair list",
    )

    def hashes(x):
        return {
            "count": x.roster.count,
            "root": x.roster.root.hex(),
            "flags": x.roster.flags,
            "keys": x.keys_hash.hex(),
            "pairs": x.pairs_hash.hex(),
            "weights": x.weights_hash.hex(),
        }

    return {
        "previous": hashes(c.previous),
        "current": hashes(c.current),
        "v1": sha256(c.v1).hexdigest(),
        "hypotheticalV2": sha256(c.v2).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--day1", type=Path)
    parser.add_argument("--trial05", type=Path)
    parser.add_argument("--trial06", type=Path)
    parser.add_argument("--trial07", type=Path)
    args = parser.parse_args()
    expected = parse(Path(__file__).with_name("comparisons.json").read_bytes())

    def report(name, t):
        result = summarize(t)
        check(result == expected[name], "different comparison for " + name)
        print(
            name,
            result["current"]["count"],
            result["current"]["pairs"],
            result["hypotheticalV2"],
        )

    for label, t in examples().items():
        report(label, t)
    if args.day1 is not None:
        report("day1", day1(args.day1))
    for name, size in [("trial05", 1000), ("trial06", 2000), ("trial07", 4096)]:
        folder = getattr(args, name)
        if folder is not None:
            report(name, projection(folder, size))


if __name__ == "__main__":
    main()
