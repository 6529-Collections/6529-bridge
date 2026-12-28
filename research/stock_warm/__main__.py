"""Test a year of undisplayed work, then alternative publication windows."""

import argparse
from pathlib import Path

from .replay import replay

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    fields = (
        "public",
        "artifacts",
        "app",
        "reference",
        "early",
        "warm",
        "references",
        "work",
    )
    for name in fields:
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    trial = replay(*(getattr(args, k).resolve() for k in fields))
    print(trial["receipts"], trial["prepared"])
