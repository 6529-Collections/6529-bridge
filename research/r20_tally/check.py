"""Run first-inclusion and authenticated row tests against V37 and both V38 branches."""

import argparse
import json
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.long_link.build import replace
from research.r20_directory.check import ART, NATIVE, fixture

from . import transform

HERE = Path(__file__).resolve().parent
BUILD = "15719076dafabae93b758ebb411c3f52aa14b38860b109f11a9718957fadb6b8"
FIXTURE = {
    256: "a650b22ad28ff2c8c79cee422812b1e6331ff57456cc1b2a5341983316cacc68",
    1024: "984100c84bae196c5fe59a9fb725b907935c1054ff12bfbd8f488ec06e74c880",
}
HOST = "test/r19/compact/R20Medium.sol"
ROSTER = NATIVE + "R20Roster.sol"
SOURCES = {
    "foundry.toml": ART["foundry.toml"],
    "test/r19/CheckpointBls.sol": ART["test/r19/CheckpointBls.sol"],
    ROSTER: "419aee677177b4037b8e65fedada619b7350c384a3d729cb5c2b4fd4427fc360",
    HOST: "5f41d12e225e6bc1d9367f2a1373718c469b2dc4960afd44f0fe534b681cd8a8",
}


def test(base, archive, work):
    check(
        not any(work.is_relative_to(p) for p in (HERE.parents[1], base, archive)),
        "fresh scratch",
    )
    check(shutil.disk_usage(work.parent).free > 16 * 2**30, "storage")
    build = (base / "build.json").read_bytes()
    check(
        sha256(build).hexdigest() == BUILD and json.loads(build)["seats"] == 1024, "V37"
    )
    work.mkdir()
    inputs = work / "fixtures"
    inputs.mkdir()
    for n, pin in FIXTURE.items():
        b = fixture(archive, n)
        check(sha256(b).hexdigest() == pin, "different signed vector")
        (inputs / str(n)).write_bytes(b)
    template = (HERE / "TallyTest.sol.inc").read_text(encoding="utf8")
    for name, pin in SOURCES.items():
        b = (base / "lab" / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(b).hexdigest() == pin, "source " + name)
        dst = work / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if name == HOST:
            host = b.decode()
            for rows in (True, False):
                transform.host(host, rows=rows)
            start = host.index(
                "        uint64 active;\n        bytes memory rows=d.loadRows();"
            )
            end = host.index("        if (previous) w.base.seen = included;", start)
            ref = (
                host[start:end]
                .replace("vote.participants", "participants")
                .replace("R20Roster.activeAt", "Base.activeAt")
            )
            template = replace(template, "        // BASE_V37", ref)
            continue
        dst.write_bytes(b)
        if name == ROSTER:
            for variation, rows in (("Tally", False), ("Rows", True)):
                new = transform.roster(b.decode(), rows=rows)
                dst.with_name(variation + ".sol").write_bytes(new.encode())
    (work / "test/Tally.t.sol").write_bytes(template.encode())
    subprocess.run(
        [
            "forge",
            "test",
            "--offline",
            "-j",
            "1",
            "--match-path",
            "test/Tally.t.sol",
            "-vv",
        ],
        cwd=work,
        stdin=subprocess.DEVNULL,
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    test(
        args.build.resolve(strict=True),
        args.archive.resolve(strict=True),
        args.work.resolve(),
    )
