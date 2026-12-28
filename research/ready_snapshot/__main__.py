"""Time the original offline Sepolia evidence and the SDK's historical refusal."""

import argparse
import json
from pathlib import Path

from .bench import measure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkpoint", required=True, help="independent root at beacon slot 11845632"
    )
    parser.add_argument(
        "--sdk", type=Path, default=Path("sdk"), help="trusted built SDK directory"
    )
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--cold", type=int, default=3)
    args = parser.parse_args()
    print(json.dumps(measure(args.checkpoint, args.sdk, args.samples, args.cold)))


if __name__ == "__main__":
    main()
