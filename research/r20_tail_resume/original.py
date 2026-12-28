"""Feed the sealed prefix to the trusted host. Exit at preparation."""

import sys
from pathlib import Path

from research.r20_resume.archive import payload

from .archive import RUN, load


def main(folder):
    for row in load(folder / "run.json", RUN)["receipts"]:
        print(payload(folder, row).hex(), flush=True)
        if sys.stdin.readline() != "mined\n":
            raise ValueError("no confirmation")
        if row["number"] == 118:
            return
    raise ValueError("missing preparation")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
