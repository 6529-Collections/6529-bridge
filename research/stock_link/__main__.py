"""Build an isolated annual verifier. Optionally exercise the sealed first seven days."""

import argparse
from pathlib import Path

from reader.codec import check

from .build import build
from .checks import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument(
        "--profile",
        choices=("y", "z"),
        default="y",
        help="choose the pinned synthetic genesis",
    )
    parser.add_argument(
        "--test", action="store_true", help="exercise the three proposer windows"
    )
    parser.add_argument(
        "--stock",
        type=Path,
        help="also exercise the closed slot-20232 synthetic evidence",
    )
    args = parser.parse_args()
    if args.stock and args.profile != "y":
        parser.error(
            "--stock exercises the seven-day Y interruption, use --test or the separate Z replay"
        )
    if args.stock:
        check(
            not args.work.resolve().is_relative_to(args.stock.resolve()),
            "do not write into the archive",
        )
    build(args.work, profile=args.profile)
    if args.test or args.stock:
        run(args.work.resolve(), args.stock)


if __name__ == "__main__":
    main()
