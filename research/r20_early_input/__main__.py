"""Recreate the 22 expected V33 warm links for a pinned synthetic history."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.r20_large_input import source as native

from .report import compare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seats", type=int, choices=(256, 1024), default=256)
    parser.add_argument("--controls", action="store_true")
    args = parser.parse_args()
    directory = args.directory.resolve(strict=True)
    dest = args.output.resolve()
    check(
        not dest.is_relative_to(directory)
        and not dest.is_relative_to(Path(__file__).resolve().parents[2])
        and not dest.exists(),
        "use a new output outside the checkout and inputs",
    )
    native.signed._read(directory, "CLOSED.json", native.pins(args.seats)["closed"])
    loaded = native.load(directory)
    report = compare(loaded)
    if args.controls:
        from .controls import controls

        print(controls(loaded))
    encoded = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()
    with dest.open("xb") as f:
        f.write(encoded)
    for k in (
        "historyHash",
        "originalHash",
        "linkHash",
        "tallyHash",
        "claimHash",
        "directClaim",
    ):
        print(k, report[k])
    print("SHA-256", sha256(encoded).hexdigest())


if __name__ == "__main__":
    main()
