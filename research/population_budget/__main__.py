"""Price the nine synthetic BLS trials from pinned, offline receipt summaries."""

import argparse
import json
from pathlib import Path

from .model import compare, load


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Create a new JSON file")
    args = parser.parse_args()
    text = json.dumps(compare(load()), indent=2)
    if args.output:
        with args.output.open("x", encoding="utf8", newline="\n") as out:
            print(text, file=out)
    else:
        print(text)


if __name__ == "__main__":
    main()
