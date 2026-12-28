"""Build and drive the private comparator with independently pinned exports."""

import json
import re
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import h, number
from reader.codec import check
from research.indexed_votes import checked, validate

from .meter import MAX, measure

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HISTORICAL = {
    1000: "5566a7ea3d7c3e2b37b24c8f1346ab8419eb68e0fd4fe18adf5e78d25287f9d5",
    2000: "378be79ed4fbc46d1e14a98bccc44279e7de56412c25f950239cc21c7a4723aa",
    4096: "82c50479d3f4faf88b7bff5cea258c8f96345a1cfedfdaf0b1ae4c8d6ae6246a",
}
SOURCES = {
    "shs/NativeDuty.sol": "381e8b2ea0b82a2f96d98344c1353e555b969d7a41f9644cae08db4b7344ab52",
    "shs/NativeShs.sol": "a43d681392c1f95e01319cb1e9117fc2b629af981e784815177734a80d56fff7",
    "sepolia/SynchronizedStanding.sol": "9475fb50f81ef99632ab41afe786153e520d75217936e3ca8d229d2ccc7545cb",
}
INIT = "b650aff7368fbf37de4dd72d8d2828e10326a4421df7d2b3443a3b18e8be3d0f"
CREATION = "fdca47cb4521d874fc8a17d7a7762fdade5eca8342d5a30ea579a11d7d4d2e9a"
ORIGINAL_REPORT = "c04adbc123eb9fbb1f8865381672e17eae2adac54ef6c04cd2fe4518b952d6d3"


def pins(args):
    """A fresh set must name all three pins. Never trust an adjacent summary."""
    if not args:
        return HISTORICAL.copy()
    selected = {}
    for value in args:
        size, _, pin = value.partition("=")
        check(
            size in ("1000", "2000", "4096") and re.fullmatch("[a-f0-9]{64}", pin),
            "expected SIZE=SHA256 with 64 lowercase hexadecimal digits",
        )
        check(int(size) not in selected, "duplicate population")
        selected[int(size)] = pin
    check(selected.keys() == HISTORICAL.keys(), "supply all three manifest pins")
    return selected


def build(work):
    """The checkout stays read-only. Compile only the verifier and the meter."""
    dst = work / "research/indexed_evm"
    dst.mkdir(parents=True)
    shutil.copyfile(HERE / "foundry.toml.in", work / "foundry.toml")
    shutil.copyfile(HERE / "Indexed.sol", dst / "Indexed.sol")
    for name, pin in SOURCES.items():
        raw = checked(ROOT / "test/r19" / name, pin)
        if name.startswith("sepolia/"):
            # Only the interface and TrialXmss. Exclude the unrelated replay.
            raw = b"".join(
                line
                for line in raw.split(b"/// Local, disposable")[0].splitlines(True)
                if not line.startswith(b"import ")
            )
        target = work / "test/r19" / name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(raw)
    subprocess.run(
        ["forge", "build", "--root", str(work), "--offline", "-j", "2"],
        cwd=work,
        stdin=subprocess.DEVNULL,
        check=True,
    )
    artifact = json.loads((work / "out/Indexed.sol/Indexed.json").read_bytes())
    creation = bytes.fromhex(artifact["bytecode"]["object"][2:])
    check(keccak(creation).hex() == CREATION, "different compiler output")
    return creation


def rows(blob, width):
    check(len(blob) % width == 0, "truncated row")
    return [blob[i : i + width] for i in range(0, len(blob), width)]


def inputs(public, population, n, pin, seen):
    # Shared preflight checks the draw, all key and grant assignments, and
    # every message. The EVM then runs the original signatures independently.
    folder = public / str(n)
    manifest = validate(public, population, n, pin, seen=seen)
    stock = json.loads(checked(population / f"{n}.json", manifest["oracleSha256"]))
    packed = bytes.fromhex(stock["packed"][2:])
    entries = rows(packed, 73)
    grants = rows(checked(folder / "grants.bin", manifest["grantsSha256"]), 136)
    check(len(grants) == len(entries) == n, "wrong population size")
    hashes = b"".join(
        h("NativeShsGrant.v1", g[:32], 3208, 8, keccak(g[32:72]), g[72:104], g[104:])
        for g in grants
    )
    order = bytearray()
    slots = []
    absent = manifest["omitted"]["index"]
    for leaf, (s, groups) in enumerate(
        zip(manifest["slots"], stock["committees"], strict=True)
    ):
        indices = sorted(i for group in groups for i in group)
        for i in indices:
            order.extend(bytes([leaf]) + i.to_bytes(2, "big") + entries[i][64:])
        raw = checked(folder / f"{3208 + leaf}.bin", s["sha256"])
        eligible = [i for i in indices if i != absent]
        votes = []
        for row, i in zip(rows(raw, 2352), eligible, strict=True):
            check(
                number(row[:4]) == i and row[8:48] == grants[i][32:72],
                "different assigned signer",
            )
            votes.append(row + entries[i][:32] + entries[i][64:])
        slots.append(votes)
    return manifest, hashes, bytes(order), slots, pin


def run(work, votes, population, selected):
    work = work.resolve()
    check(not work.is_relative_to(ROOT), "use a scratch directory outside the checkout")
    check(not work.exists(), "use a fresh scratch directory")
    check(selected.keys() == HISTORICAL.keys(), "wrong population set")
    public = votes / "public-v2"
    for n in HISTORICAL:
        checked(public / str(n) / "manifest.json", selected[n], 65536)
    seen = set()
    cases = [inputs(public, population, n, selected[n], seen) for n in HISTORICAL]
    init = checked(ROOT / "fixtures/r19/lean-xmss/init.bin", INIT)
    work.mkdir(parents=True)
    creation = build(work)
    report = {
        "sources": SOURCES,
        "init": INIT,
        "creationHash": keccak(creation).hex(),
        "maxBatch": MAX,
        "cases": [measure(case, creation, init) for case in cases],
    }
    raw = (json.dumps(report, indent=2) + "\n").encode()
    fingerprint = sha256(raw).hexdigest()
    if selected == HISTORICAL:
        check(fingerprint == ORIGINAL_REPORT, "original receipts changed")
    with (work / "receipts.json").open("xb") as out:
        out.write(raw)
    print("receipts.json SHA-256", fingerprint)
    return report
