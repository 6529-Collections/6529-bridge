"""Compare the three public-v2 vote sets with a local Prague EVM."""

import argparse
from pathlib import Path

from .replay import pins, run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "work", type=Path, help="new directory for the build and receipts"
    )
    parser.add_argument(
        "--votes", type=Path, required=True, help="directory containing public-v2"
    )
    parser.add_argument(
        "--population", type=Path, required=True, help="stock_population export"
    )
    parser.add_argument(
        "--pin",
        action="append",
        metavar="SIZE=SHA256",
        help="supply all three independent manifest pins, or omit for the original fixtures",
    )
    args = parser.parse_args()
    try:
        run(args.work, args.votes, args.population, pins(args.pin))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
