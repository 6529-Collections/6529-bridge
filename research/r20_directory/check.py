"""Reconstruct the first signed window and registered roster from sealed V36 calls."""

import argparse
import json
import os
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, num
from research.r20_large_input.frames import checked_frame
from tools.r19.compact import LINK

from . import transform

HERE = Path(__file__).resolve().parent
PINS = {
    256: (
        "35911a5fd31f0931b91d62f16226ba5af1bcf4574994604a6b5e21e4ef395161",
        "12195ac32dd568e590b3ee436a0292169a93f613f7baf733800b270e0f0b8fbb",
    ),
    1024: (
        "21d611ad6e7290fba6f4809cb670a32305afc2c92dd33165311b62252242bfdb",
        "7e90ba47f7ada02a105b56003574ce6a289d82a803fd27b19e5cfef0a5890157",
    ),
}
NATIVE = "test/r19/native/"
ART = {
    "foundry.toml": "e1d04366f729619f2617a0a503f8cac707f96a6843238e7fb749efae9b970161",
    "src/StateV2.sol": "fc0531cc81b01147f549b6ea6fe613eb0a8797b862c75302fede542e32d09df2",
    "src/r19/StateProof.sol": "c50c4df4628076d50f590190d5ce71f2444d32dc2079fd3123c3f3e425f7a552",
    "test/r19/CheckpointBls.sol": "91c86f574d16e8a95a7cd340658b902357c00a31ca47a3135ec615325911dc0a",
    "test/r19/compact/R20Medium.sol": "b7bf1be38dfdc2a9f1a89fbb67e59419ce46cdea84813342268cf8681b930ba4",
    NATIVE
    + "R20Body.sol": "1a1697199e49aad7fb9ea7b563dd8ccbc48eb5b8baeb2a56e762f34120fe3097",
    NATIVE
    + "R20Evidence.sol": "ca544001782f87732f51db181eeb627941b8a37907577f68af83af06d57dd7d9",
    NATIVE
    + "R20Roster.sol": "4bd7a4ac78b4e8b054a4918807a2c7323c9b2d08f85c572a47eba5fe5c0f3a4c",
    "research/r20_tx/R20Tx.sol": "59450cfb0df555406bf736053819b3d434323c4d396e97da29fa308e2a7e22e0",
}


def read(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest, "wrong pin " + path.name)
    return data


def fixture(base, n):
    b, s = PINS[n]
    build = json.loads(read(base / f"c{n}" / "build.json", b))
    root = base / f"direct{n}"
    summary = json.loads(read(root / "summary.json", s))
    check(summary["build"] == build and build["seats"] == n, "different build")
    folder = root / "reuse"
    doc = json.loads(read(folder / "run.json", summary["cases"]["reuse"]["receipts"]))

    def call(sig, many=False):
        name, typ = sig[:-1].split("(")
        bodies = []
        for rec in doc["receipts"]:
            if rec["action"] != "R20Medium." + name or not rec["accepted"]:
                continue
            number = rec["number"]
            check(
                type(number) is int and rec["dataFile"] == str(number) + ".bin",
                "not a numbered file",
            )
            data = read(folder / rec["dataFile"], rec["sha256"])
            check(data[:4] == keccak(sig.encode())[:4], "selector")
            result = decode(typ.split(","), data[4:])
            if not many:
                return result
            bodies.append(result[0])
        check(bodies, "no calls")
        return bodies

    pages = call("stage(bytes)", True)
    pairs, order = call("register(bytes,bytes)")
    day, digest, rows = call("install(uint32,bytes32,bytes)")
    check(
        day == 20746 and keccak(pairs) == digest and len(pages) == n // 32, "directory"
    )
    (packet,) = call("handover(bytes)")
    links, w, memo, start, stop = decode(
        [LINK + "[]", "bytes", "bytes", "uint8", "uint8"], packet
    )
    check(
        len(links) == 1 and w == rows and not memo and start == 0 and stop == 7,
        "first window",
    )
    link = links[0]
    proofs, frames = link[-2:]
    net, roster = frames[0][1][0], frames[0][1][11]
    check(
        len(frames) == 7 and link[0][1][2] == 264 and link[0][1][11] == roster,
        "checkpoint",
    )
    votes = []
    for slot, frame in enumerate(frames, 280):
        projected, vote = checked_frame(frame[0], frame[1], frame[-1], slot, n // 8)
        check(projected == frame, "frame")
        check(num(vote[:8]) == slot - 1 and vote[120:152] == roster, "last vote")
        votes.append((vote, frame[4][0]))
    return encode(
        [
            "(bytes[],bytes,bytes,bytes,bytes32,bytes32,bytes32,bytes,bytes,(bytes,bytes)[])"
        ],
        [
            (
                pages,
                pairs,
                order,
                rows,
                net,
                roster,
                frames[0][0][60:92],
                proofs[4],
                proofs[5],
                votes,
            )
        ],
    )


def run(base, work):
    check(
        not work.is_relative_to(HERE.parents[1]) and not work.is_relative_to(base),
        "separate build",
    )
    check(shutil.disk_usage(work.parent).free > 16 * 2**30, "free space")
    work.mkdir()
    if os.name != "nt":
        (work / "temp").mkdir()
        os.environ.update(TMP=str(work / "temp"), TEMP=str(work / "temp"))
    for name, pin in ART.items():
        raw = (base / "c1024/lab" / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(raw).hexdigest() == pin, "source " + name)
        dst = work / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith("/R20Medium.sol"):
            transform.host(raw.decode())
            continue
        if name.endswith(("/R20Roster.sol", "/R20Evidence.sol")):
            dst.with_name("Base" + dst.name).write_bytes(raw)
            fn = transform.roster if name.endswith("Roster.sol") else transform.evidence
            raw = fn(raw.decode()).encode()
        dst.write_bytes(raw)
    (work / "fixtures").mkdir()
    for n in PINS:
        data = fixture(base, n)
        (work / "fixtures" / str(n)).write_bytes(data)
        print("V36", n, len(data), sha256(data).hexdigest(), flush=True)
    (work / "test/Directory.t.sol").write_bytes(
        (HERE / "DirectoryTest.sol.inc").read_bytes()
    )
    subprocess.run(
        [
            "forge",
            "test",
            "--offline",
            "-j",
            "1",
            "--match-path",
            "test/Directory.t.sol",
            "-vv",
        ],
        cwd=work,
        stdin=subprocess.DEVNULL,
        check=True,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("base", type=Path)
    cli.add_argument("work", type=Path)
    args = cli.parse_args()
    run(args.base.resolve(strict=True), args.work.resolve())
