"""Rebuild the action-c bootstrap and two optional V27 helper guards in scratch."""

import json
import os
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20_reuse import outbound as src
from research.r20_small64 import build as v27
from tools.r19.sepolia import raw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = Path(os.environ.get("R20_ACTION27_OUTPUT", v27.FINAL / "r20-action27")).resolve()
BASE = v27.WORK / "small"
OLD = bytes.fromhex("d83dbc85eb098bc1ac2d2a28aaa8c63c4f439842f88c067bc59eef2f022568a5")
NATIVE = {
    v27.P: "95249510b3d1931c669f25f08c4abe7360cf953f0678e4abcd5f8bc6f46b6a86",
    v27.C: "ca11a588f5f8a8cc8a15838de1c0f1c2a902667fdd011cdbbb4fd252eca1b43f",
    v27.N
    + "R20Body.sol": "3e77c38ed06fc1844cb4361c8aa2b5cd6a3d68687e495186e87f5136ddea8b34",
    v27.N
    + "R20Evidence.sol": "1469ec678e5fd952e80f318a1dfd63565f44f492869ccb9649d0d995c93767d3",
    v27.N
    + "R20Roster.sol": "9c82e752ae4880659e03a89439cfabba66c1550fcdcb2c7908852c4464d65074",
}
EXTRA = {
    "research/r20_reuse/PairDelivery.sol": "f5194043487b228affe1c30e2f387cd8a06ddee29974b37579b2fd1f5cce22ea",
    "research/r20_reuse/PairRecord.sol": "7ca92cee5e206c71627a308a449ea51becf18ac0ec406df5f95830dd7c8467f8",
    "research/r20_precheck/CheckedPairRecord.sol": "75ec6f6ef738b742e4c038a104d3a126c1495b29237c31381644c79141a61319",
    "research/r20/RecordReceiver.sol": "5228d6638476dde693bb01c73bd5abef7721d4e3f8090e934ee16f0c009589a7",
    "research/r20/RecordPolicy.sol": "7eb7747ce604804b2b8500b619b4cacabfb50b3275beb90389957d62cd52bfa2",
}
RECEIVER = "RecordReceiver"
CONTROLLER = "R20Medium"
GUARDS = ("PairDelivery", "CheckedPairRecord")
OUT = Path("work/foundry-out")
READERS = Path(os.environ.get("R20_ACTION27_READERS", ROOT / "work/r20-out")).resolve()


def reserve():
    check(
        shutil.disk_usage(WORK).free > 19.75 * 2**30
        and sum(p.stat().st_size for p in WORK.rglob("*") if p.is_file()) < 100 * 2**20,
        "disk reserve",
    )


def save(path, data):
    encoded = json.dumps(data, sort_keys=True, indent=2).encode() + b"\n"
    with path.open("xb") as out:
        out.write(encoded)
    return sha256(encoded).hexdigest()


def diff(a, b):
    check(len(a) == len(b), "unexpected code size change")
    return [[i, x, y] for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y]


def build(folder):
    reserve()
    check(folder.resolve().parent == WORK and not folder.exists(), "fresh build")
    pins = parse(
        v27.load(
            v27.HERE / "pins.json",
            "7c32833e1fa85e744094bd56cf7cefcf09fdccf73ec62b964e4fd7e64e472e39",
        )
    )
    pins.update(NATIVE)
    report = {"source": {}, "artifacts": {}}
    for path, digest in (pins | EXTRA).items():
        original = v27.load((ROOT if path in EXTRA else BASE) / path, digest)
        body = original
        if path == v27.C:
            body = body.replace(OLD.hex().encode(), src.PIN.hex().encode())
            check(original.count(OLD.hex().encode()) == 1, "anchor substitution")
        if Path(path).stem in GUARDS:
            check(body.count(b" != 24") == 1, "version guard")
            body = body.replace(b" != 24", b" != 27")
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        report["source"][path] = {
            "base": digest,
            "sha256": sha256(body).hexdigest(),
            "changes": diff(original, body),
        }
    subprocess.run(
        [
            "forge",
            "build",
            "--offline",
            "--no-cache",
            "-j",
            "1",
            v27.C,
            "research/r20_precheck/CheckedPairRecord.sol",
        ],
        cwd=folder,
        stdin=subprocess.DEVNULL,
        check=True,
    )
    original_sizes = parse(
        v27.load(
            BASE / "sizes.json",
            "7b1782b66c7b9ea7f5ad2137c0cfa68df271944567b9617028b21994f97fc724",
        )
    )
    for name in (*v27.MODULES, CONTROLLER, *GUARDS, RECEIVER):
        if name in original_sizes:
            base = BASE / OUT
        elif name == RECEIVER:
            base = READERS
        else:
            base = v27.FINAL / "r20-precheck/out"
        a, b = [
            parse(v27.artpath(out, name).read_bytes()) for out in (base, folder / OUT)
        ]
        check(a["methodIdentifiers"] == b["methodIdentifiers"], "interface drift")
        item = {}
        for k in ("bytecode", "deployedBytecode"):
            old, new = [raw(x[k]["object"]) for x in (a, b)]
            changes = diff(old, new)
            if name in original_sizes:
                check(
                    keccak(old).hex()
                    == original_sizes[name][
                        "creation" if k == "bytecode" else "digest"
                    ],
                    "different V27 source",
                )
            if name == CONTROLLER and k == "bytecode":
                check(
                    old.count(OLD) == 1 and old.replace(OLD, src.PIN) == new,
                    "more than the native anchor changed",
                )
            elif name in GUARDS:
                offsets = {
                    "PairDelivery": {"bytecode": [1201], "deployedBytecode": [759]},
                    "CheckedPairRecord": {"bytecode": [247], "deployedBytecode": []},
                }
                check(
                    changes == [[i, 24, 27] for i in offsets[name][k]],
                    "unexpected helper changes",
                )
            else:
                check(not changes, "different runtime or helper")
            item[k] = {
                "length": len(new),
                "base": keccak(old).hex(),
                "keccak": keccak(new).hex(),
                "changes": changes,
            }
        item["metadata"] = [
            sha256(x["rawMetadata"].encode()).hexdigest() for x in (a, b)
        ]
        report["artifacts"][name] = item
    print("build", save(folder / "manifest.json", report))
    reserve()


if __name__ == "__main__":
    build(WORK / sys.argv[1])
