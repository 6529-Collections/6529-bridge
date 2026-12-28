"""Compile-only sparse 20-rule calendar check. Never deploy with a placeholder profile."""

import json
import sys
from pathlib import Path

from reader.codec import check
from tools.r19.native_fixture import FIRST

from .build import Clock, build


def check_sizes(path):
    changes = tuple((i + 1, i * 288) for i in range(18)) + ((20, 18 * 288),)
    # FIRST is a pin for the 18-entry older test. No constructor invocation.
    out = build(path, Clock(20746, 300000, changes, 21), FIRST)
    for name in ("R20Body", "R20Evidence", "R20Relay"):
        info = json.loads((out / (name + ".sol") / (name + ".json")).read_bytes())
        size = [
            (len(info[k]["object"]) - 2) // 2 for k in ("bytecode", "deployedBytecode")
        ]
        check(size[0] < 46000 and size[1] <= 24576, "size bound exceeded")
        print(name, *size)


if __name__ == "__main__":
    check_sizes(Path(sys.argv[1]))
