"""Recheck three pinned public vote archives offline or explicitly create new test-only samples."""

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import statistics
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from reader.codec import check, parse

from . import FIRST, GRANT, POPULATION, RECORD, SLOTS, VOTES, checked, load_stock, validate

HERE = Path(__file__).resolve().parent
ARCHIVE = "b5a60158a1bbd881f43117ffd62b0902be2a51e17eb3000edcae220c322ffb80"
COMMIT = "5693a0f899bf77f02e59c567e88c8ac22302555a"


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("work", type=Path, help="Private output and scratch directory outside this checkout")
    parser.add_argument("--archive", required=True, type=Path, help="leanVM bindings-v0.26.0 tar.gz")
    parser.add_argument("--population", required=True, type=Path, help="stock_population export directory")
    parser.add_argument("--votes", type=Path, help="Optional stock_votes export directory")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--generate-test-only", action="store_true", help="Generate fresh throwaway test keys in memory")
    group.add_argument("--pin", action="append", metavar="SIZE=SHA256", help="One independent pin per manifest")
    args = parser.parse_args(argv)
    args.pins = {}
    for pin in args.pin or []:
        match = re.fullmatch(r"(1000|2000|4096)=([0-9a-f]{64})", pin)
        if not match or int(match[1]) in args.pins:
            parser.error("expected a unique SIZE=SHA256 pin per roster")
        args.pins[int(match[1])] = match[2]
    if not args.generate_test_only and args.pins.keys() != POPULATION.keys():
        parser.error("supply pins for 1000, 2000 and 4096")
    return args


def aggregate(pins):
    check(pins.keys() == POPULATION.keys(), "wrong roster selection")
    data = b"6529.IndexedVotes.Public.v2" + b"".join(
        n.to_bytes(4, "big") + bytes.fromhex(pins[n]) for n in sorted(pins)
    )
    return sha256(data).hexdigest()


def unpack(path, root):
    archive = checked(path, ARCHIVE, 16_000_000)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        check(tar.pax_headers.get("comment") == COMMIT, "wrong leanVM revision")
        for member in tar:
            if not member.isfile():
                continue
            prefix, *parts = PurePosixPath(member.name).parts
            check(prefix == "leanVM-bindings-v0.26.0" and ".." not in parts and "\\" not in member.name,
                  "unexpected archive path")
            if parts != ["Cargo.toml"] and not (
                len(parts) >= 3 and parts[0] == "crates" and parts[1] in ("lean_xmss", "keccak256")
            ):
                continue
            target = root.joinpath(*parts)
            check(target.resolve().is_relative_to(root.resolve()), "archive path outside workspace")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                out.write(tar.extractfile(member).read())


def invoke(command, scratch, timeout=300):
    env = dict(os.environ, CARGO_TARGET_DIR=str(scratch / "target"), CARGO_NET_OFFLINE="true",
               CARGO_INCREMENTAL="0", RUSTUP_AUTO_INSTALL="0", TMP=str(scratch),
               TEMP=str(scratch), TMPDIR=str(scratch))
    result = subprocess.run(command, cwd=scratch, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=timeout)
    if result.returncode:
        raise ValueError(f"{Path(command[0]).name} failed: " + result.stderr.decode(errors="replace")[-1500:])
    return result.stdout


def build(archive, scratch):
    unpack(archive, scratch / "leanvm")
    package = scratch / "runner"
    (package / "src").mkdir(parents=True)
    for name in ("Cargo.toml.in", "Cargo.lock", "src/main.rs"):
        shutil.copyfile(HERE / name, package / name.removesuffix(".in"))
    invoke(["cargo", "+1.96.0", "build", "--offline", "--locked", "--release", "-j", "2",
            "--manifest-path", package / "Cargo.toml"], scratch)
    return scratch / "target" / "release" / ("indexed-votes.exe" if os.name == "nt" else "indexed-votes")


def snapshot(public, target, pins):
    """Copy only pinned public input bytes so both readers see the same files."""
    for n, pin in pins.items():
        source, dest = public / str(n), target / str(n)
        dest.mkdir(parents=True)
        manifest = checked(source / "manifest.json", pin, 65536)
        (dest / "manifest.json").write_bytes(manifest)
        doc = parse(manifest)
        table = checked(source / "grants.bin", doc["grantsSha256"], n * GRANT)
        (dest / "grants.bin").write_bytes(table)
        check(len(doc["slots"]) == SLOTS, "incomplete epoch")
        for leaf, slot in enumerate(doc["slots"]):
            name = f"{FIRST + leaf}.bin"
            data = checked(source / name, slot["sha256"], n // SLOTS * RECORD)
            (dest / name).write_bytes(data)


def replay(exe, scratch, verified):
    times = {n: [] for n in POPULATION}
    for _ in range(5):
        lines = invoke([exe, "verify", scratch], scratch).splitlines()
        for n, line in zip(POPULATION, lines, strict=True):
            result = parse(line)
            saved = verified[n]
            for row, original in zip(result["slots"], saved["slots"], strict=True):
                check(all(row[k] == v for k, v in original.items() if k not in ("signMs", "verifyMs")),
                      "native replay disagrees on a slot")
            check(all(result[k] == v for k, v in saved.items() if k != "slots" and not k.endswith("Ms")),
                  "native replay disagrees on the epoch")
            times[n].append(result["verifyMs"])
    return times


def run(args):
    work = args.work.resolve()
    check(not work.is_relative_to(HERE.parents[1]), "use a private directory outside the checkout")
    if args.generate_test_only:
        work.mkdir(parents=True, exist_ok=True)
        check(not any(work.iterdir()), "generation requires an empty directory")
    else:
        check((work / "public-v2").is_dir(), "expected existing public-v2")
    with TemporaryDirectory(dir=work) as directory:
        scratch = Path(directory)
        public = scratch / "public-v2"
        (scratch / "population").mkdir()
        for n, pin in POPULATION.items():
            load_stock(args.population, n)
            name = f"{n}.json"
            (scratch / "population" / name).write_bytes(checked(args.population / name, pin))
            if args.votes is not None:
                checked(args.votes / name, VOTES[n])
        if not args.generate_test_only:
            snapshot(work / "public-v2", public, args.pins)
        exe = build(args.archive, scratch)
        if args.generate_test_only:
            invoke([exe, "--generate-test-only", scratch], scratch, timeout=900)
            pins = {n: sha256((public / str(n) / "manifest.json").read_bytes()).hexdigest() for n in POPULATION}
        else:
            pins = args.pins
        seen = set()
        verified = {n: validate(public, args.population, n, pins[n], votes=args.votes, seen=seen)
                    for n in POPULATION}
        times = replay(exe, scratch, verified)
        results = []
        for n, row in verified.items():
            credits = sum(slot["eligible"] for slot in row["slots"])
            results.append(dict(keys=n, votes=row["votes"], eligible=credits, ignored=row["votes"] - credits,
                                signedManifestSha256=pins[n], grantPin=row["grantPin"],
                                timely=row["timelyWeight"], late=row["afterLate"] - row["timelyWeight"],
                                total=row["afterLate"], minimum=row["minimumVote"],
                                signatureBytes=row["signatureBytes"], wireBytes=row["wireBytes"],
                                medianVerifyMs=statistics.median(times[n])))
        summary = dict(synthetic=True, upstream=COMMIT, stockVotesCompared=args.votes is not None,
                       aggregateSha256=aggregate(pins), rosters=results)
        if args.generate_test_only:
            shutil.copytree(public, work / "public-v2")
            with (work / "summary.json").open("xb") as out:
                out.write((json.dumps(summary, indent=2) + "\n").encode())
        return summary


if __name__ == "__main__":
    print(json.dumps(run(arguments()), indent=2))
