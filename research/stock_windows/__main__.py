"""Choose handovers from a sealed local archive. No proof generation or RPC."""

import argparse
import json
from pathlib import Path

from research.stock_index import Pin

from . import Reader, plan, proofclock, terminal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    profile = parser.add_mutually_exclusive_group(required=True)
    profile.add_argument("--proofclock", action="store_true")
    profile.add_argument("--stock", nargs=2, metavar=("SLOT", "TIP_SHA256"))
    parser.add_argument(
        "--profile",
        choices=("y", "z"),
        default="y",
        help="choose the pinned stock genesis",
    )
    parser.add_argument("--days", type=int, required=True)
    parser.add_argument("--terminal", action="store_true")
    parser.add_argument("--epoch", type=int)
    parser.add_argument("--height", type=int)
    args = parser.parse_args()
    try:
        if args.proofclock:
            if args.profile != "y":
                parser.error("stock profiles require --stock")
            source = proofclock(args.directory)
        else:
            pin = Pin(int(args.stock[0]), args.stock[1], profile=args.profile)
            source = Reader.open(args.directory, pin, profile=args.profile)
        route = plan(source, args.days)
        result = {"route": route}
        if not route["stop"] and (
            args.terminal or args.epoch is not None or args.height is not None
        ):
            result["terminal"] = terminal(
                source, route, epoch=args.epoch, height=args.height
            )
        print(json.dumps(result, indent=2))
        if route["stop"]:
            parser.exit(1)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
