"""Compare two finite publication strategies using pinned offline history."""

import argparse
from pathlib import Path

from reader.codec import check

from .archive import HORIZONS, PINS, Archive, bootstrap
from .build import MODES, ROOT, build
from .evidence import compare, summarize
from .meter import smoke
from .run import drill, run_one


def run(work, start, paths):
    work = work.resolve()
    check(
        not work.is_relative_to(ROOT) and not work.exists(),
        "use a new directory outside the checkout",
    )
    anchor = bootstrap(start)
    inputs = {
        k: Archive(anchor, path, k) for k, path in paths.items() if path is not None
    }
    check(inputs, "supply an independent month or year archive")
    work.mkdir(parents=True)
    for mode in MODES:
        dest = work / mode
        smoke(dest, anchor, build(dest, mode))
    for label, source in inputs.items():
        for days in HORIZONS[label]:
            loop, marker = [run_one(source, work / mode, days) for mode in MODES]
            compare(loop, marker)
        if label == "month":
            for mode in MODES:
                drill(source, work / mode)
        print("summary", summarize(work, label), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="fresh private output directory")
    parser.add_argument(
        "--start",
        type=Path,
        required=True,
        help="directory containing anchor.json and start.abi",
    )
    for label in PINS:
        parser.add_argument(
            "--" + label, type=Path, help=f"independent {label} reader output"
        )
    args = parser.parse_args()
    try:
        run(args.work, args.start, {label: getattr(args, label) for label in PINS})
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
