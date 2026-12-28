"""Compare unit-count G1ADD against the unchanged G1MSM on registered test keys."""

import argparse
import subprocess
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.long_link.build import replace
from research.r20_large_input import source
from research.r20_large_roster.payload import pages
from research.r20_pick.edges import PINS
from research.r20_routine.budget import fresh, space

from .transform import HERE


def check_registered(archive, lab, work):
    fresh(work, [archive, lab])
    for name in ("foundry.toml", "test/r19/CheckpointBls.sol"):
        contents = (lab / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(contents).hexdigest() == PINS[name], "reference changed")
        dst = work / name
        dst.parent.mkdir(exist_ok=True, parents=True)
        dst.write_bytes(contents)
    loaded = source.load(archive)
    trials = list(pages(loaded.rows[source.FIRST][:128]))
    check(len(trials) == 4 and all(len(p) == 32 * 176 for p in trials), "page size")
    (work / "fixtures").mkdir()
    (work / "fixtures/first128").write_bytes(b"".join(trials))
    template = (HERE / "Test.sol.inc").read_text(encoding="utf-8")
    fold = (HERE / "Fold.sol.inc").read_text(encoding="utf-8")
    fold = replace(fold, "CHECKED_CONTROLLER", "address(this)")
    test = replace(template, "    // INSERT_FOLD", fold)
    (work / "test/Unit.t.sol").write_bytes(test.encode())
    subprocess.run(
        [
            "forge",
            "test",
            "--offline",
            "-j",
            "1",
            "--match-path",
            "test/Unit.t.sol",
            "-vv",
        ],
        check=True,
        cwd=work,
        stdin=subprocess.DEVNULL,
    )
    space(work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("lab", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    check_registered(
        args.archive.resolve(strict=True),
        args.lab.resolve(strict=True),
        args.work.resolve(),
    )
