"""Run the original checks against the additional frozen Trial 07 profile."""

from pathlib import Path
from sys import argv
from research.many_roles import checks as registry
from research.descriptor_keys import checks as frames
from reader.codec import check

SEAL = "c5a00848af58d6a43a5673b9938e5d97b3ab9c907514c92b62dda92bd26b5d74"
PROFILE = "a612fd54f40bb36008eecdc4f6eccfb0433aa117fa808acf7c6b7c07066bf0ff"


def original(archive, pins, prefix, roles, output):
    check(registry.PINS.setdefault(4096, SEAL) == SEAL, "other profile")
    registry.run(archive, pins, prefix, roles, output, 4096)


if __name__ == "__main__":
    if argv[1] == "frames":
        check(frames.EXPECTED.setdefault(4096, PROFILE) == PROFILE, "different frame profile")
        frames.run(*map(Path, argv[2:]), 4096)
    else:
        original(*map(Path, argv[1:]))
