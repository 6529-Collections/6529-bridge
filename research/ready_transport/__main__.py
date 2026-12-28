"""Rehearse a bounded transfer with the sealed historical SDK result."""

import argparse
import json
from pathlib import Path

from .replay import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--sdk", type=Path, default=Path("sdk"))
    parser.add_argument("--rates", type=int, nargs="+", default=(16, 32, 128))
    parser.add_argument("--wait-ms", type=int, default=100)
    args = parser.parse_args()
    print(
        json.dumps(
            run(args.checkpoint, args.sdk, args.rates, args.wait_ms), sort_keys=True
        )
    )


if __name__ == "__main__":
    main()
