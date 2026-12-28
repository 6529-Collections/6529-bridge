"""Feed the pinned initial requests to a local host until the prepare receipt."""

import sys
from pathlib import Path

from .archive import PREPARE, archive, payload


def main(folder):
    for row in archive(folder)["receipts"]:
        if row["number"] > PREPARE:
            return
        print(payload(folder, row).hex(), flush=True)
        if sys.stdin.readline() != "mined\n":
            raise ValueError("no confirmation")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
