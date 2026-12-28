"""Check a fresh finite stock recovery on an isolated Prague chain."""

import argparse
from pathlib import Path

from reader.codec import check
from research.stock_index import Pin

from .run import record, run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--public", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--tip", nargs=2, metavar=("SLOT", "SHA256"), required=True)
    parser.add_argument("--days", type=int, required=True)
    parser.add_argument("--profile", choices=("y", "z"), default="y")
    parser.add_argument("--epoch", type=int)
    parser.add_argument("--index", nargs=2, metavar=("FILE", "SHA256"))
    args = parser.parse_args()
    pin = Pin(int(args.tip[0]), args.tip[1], profile=args.profile)
    work = args.work.resolve()
    check(
        0 <= args.days <= 366
        and not work.exists()
        and not work.is_relative_to(Path(__file__).resolve().parents[2])
        and not work.is_relative_to(args.public.resolve()),
        "choose a supported duration and fresh work directory",
    )
    work.mkdir(parents=True)
    record(
        work,
        run(
            work,
            args.public,
            pin,
            args.artifacts,
            args.days,
            args.epoch,
            index=args.index,
        ),
    )


if __name__ == "__main__":
    main()
