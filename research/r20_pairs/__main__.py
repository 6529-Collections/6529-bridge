"""Run the fixed v2 archive, separate scheduling experiment and refusal controls."""

import argparse
import json
from pathlib import Path
from shutil import disk_usage

from reader.codec import check
from research.r20_list import projection

from .build import build
from .controls import run
from .replay import experiment


def write(path, values):
    with path.open("xb") as f:
        f.write((json.dumps(values, sort_keys=True, indent=2) + "\n").encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    check(
        not work.is_relative_to(args.archives.resolve()),
        "use a separate work directory",
    )
    out = build(work)
    results = {}
    for index, n in enumerate((1000, 2000, 4096), 5):
        check(disk_usage(work).free > 19 * 2**30, "insufficient reserve")
        name = "seats-05-through-320" if index == 5 else f"seats-0{index}"
        t = projection(args.archives / name, n)
        if index == 5:
            results["controls"], receipts = run(out, t)
            write(work / "controls.json", receipts)
        results[str(n)], receipts = experiment(out, t, args.archives)
        write(work / f"receipts-{n}.json", receipts)
        write(work / f"prices-{n}.json", results[str(n)])
    write(work / "summary.json", results)


if __name__ == "__main__":
    main()
