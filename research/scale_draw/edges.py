"""Optional cold Lab smoke tests on a built variant. Never use an external chain."""

import argparse
from pathlib import Path

from tools.r19 import scale_roster as u
from tools.r19.scale_roster_test import sample


def exercise(artifacts, n):
    profile = sample(n)
    mix = u.word(86)
    with u.chain() as rpc:
        lab = u.Lab(rpc, artifacts)
        lab.push(u.NAME, "constructor", profile.network, profile.root, n)
        offset, page, branch = next(profile.pages())
        broken = bytearray(page)
        broken[33] ^= 1
        lab.push(u.NAME, "append", offset, bytes(broken), branch, refused="BadProof()")
        lab.push(u.NAME, "prepare", 0, mix, refused="BadRoster()")
        u.populate(lab, profile)
        lab.push(u.NAME, "indices", 7, mix, refused="MissingDuty()")
        u.prepare(lab, profile, 0, mix)
        u.prepare(lab, profile, 359, mix)
        lab.push(u.NAME, "prepare", 360, mix, refused="BadRoster()")
        lab.push(u.NAME, "indices", 0, mix, refused="MissingDuty()")
        lab.push(u.NAME, "indices", 7, u.word(87), refused="MissingDuty()")
        lab.push(u.NAME, "slice", 7, mix, 2000, refused="MissingDuty()")
        if n > 512:
            u.check(lab.call(u.NAME, "key", 512) == u.word(513), "wrong second page")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path, help="One variant's compiled out directory")
    args = parser.parse_args()
    for n in (1, 2, 3, 4, 5, 511, 512, 513, 1600, 1601):
        exercise(args.artifacts, n)
        print(n, "passed")


if __name__ == "__main__":
    main()
