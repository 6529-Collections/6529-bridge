"""One local publication after five independent restarts of the source reader."""

import argparse
from pathlib import Path

from .replay import replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    report = replay(
        args.public.resolve(),
        args.artifacts.resolve(),
        args.reference.resolve(),
        args.work.resolve(),
    )
    for key in (
        "success",
        "publication",
        "choices",
        "acceptedEpoch",
        "refused",
        "receipts",
    ):
        print(key, report[key])


if __name__ == "__main__":
    main()
