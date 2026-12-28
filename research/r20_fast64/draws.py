"""Isolated Solidity unit tests on synthetic in-memory and storage tables."""

import argparse
import os
from pathlib import Path

from reader.codec import check

from .build import CLOCK, HERE, dependencies, roster, v25


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work", type=Path)
    work = cli.parse_args().work.resolve()
    check(not work.is_relative_to(v25.ROOT), "outside source")
    dependencies()
    v25.reserve(work.parent)
    work.mkdir()
    os.environ.update(TMP=str(work), TEMP=str(work))
    src = v25.generate(work / "template", CLOCK)
    dest = work / "checks"
    for path in (Path("foundry.toml"), v25.NATIVE.parent / "CheckpointBls.sol"):
        v25.put(dest, path, (src / path).read_text(encoding="utf-8"))
    root = v25.NATIVE / "R20Roster.sol"
    reference = v25.roster((src / root).read_text(encoding="utf-8"))
    v25.put(dest, v25.NATIVE / "Reference.sol", reference)
    v25.put(dest, root, roster(reference))
    test = v25.NATIVE / "Draws.t.sol"
    v25.put(dest, test, (HERE / "Draws.t.sol.in").read_text(encoding="utf-8"))
    v25.forge(dest, "test", "--match-path", test.as_posix(), "--fuzz-seed", "0x6529")


if __name__ == "__main__":
    main()
