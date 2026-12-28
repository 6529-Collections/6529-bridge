"""Write a single offline, deterministic report for the pinned synthetic archive."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.r20_large_input import source as native

from .report import report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seats", type=int, choices=(256, 1024), default=256)
    parser.add_argument("--controls", action="store_true")
    args = parser.parse_args()
    source = args.directory.resolve(strict=True)
    dest = args.output.resolve()
    check(
        not dest.exists()
        and not dest.is_relative_to(source)
        and not dest.is_relative_to(Path(__file__).resolve().parents[2]),
        "use a fresh external output path",
    )
    native.signed._read(source, "CLOSED.json", native.pins(args.seats)["closed"])
    a = native.load(source)
    result = report(a)
    if args.controls:
        from .controls import controls

        print(controls(a, result))
    raw = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    with dest.open("xb") as f:
        f.write(raw)
    print("sha256", sha256(raw).hexdigest())
    print(len(result["pairs"]), "pairs", len(result["acceptedSlots"]), "accepted slots")
    print(result["refused"])
    for name, r in result["routes"].items():
        print(name, len(r["pairs"]), r["historyHash"])


if __name__ == "__main__":
    main()
