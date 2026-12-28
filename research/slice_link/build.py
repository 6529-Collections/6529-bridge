"""Build the compact transport against each frozen verifier in an isolated tree."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.many_link.build import ROOT, HERE as BASE, SELECTORS, generate, replace

HERE = Path(__file__).resolve().parent
VERSIONS = {1000: (8, 12), 2000: (10, 13), 4096: (11, 14)}


def _original(dest):
    dest.mkdir(parents=True)
    for name, expected in json.loads((BASE / "sources.json").read_bytes()).items():
        data = (ROOT/name).read_bytes()
        check(sha256(data).hexdigest() == expected, "different source: " + name)
        if name.endswith(".t.sol"):
            continue
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def _adapt(src, name, size):
    old, new = VERSIONS[size]
    src = replace(src, "pragma solidity 0.8.37;", """pragma solidity 0.8.37;

import {Slices} from "../slice_link/Slices.sol";""")
    src = replace(src, "contract " + name, "contract SliceLink")
    src = replace(src, "6529." + name + ".v1", "6529.SliceLink.v1")
    src = replace(src, f"f.txHistoryAcc,\n            {old}", f"f.txHistoryAcc,\n            {new}")
    src = replace(src, "keccak256(abi.encode(f.voters, f.hashes))", "Slices.commit(f.voters, f.hashes)")
    src = replace(src, "uint32[] calldata indices, bytes[] calldata signatures",
                  "uint32[] memory indices, bytes[] memory signatures")
    left = src.index("    function votes(")
    right = src.index("        b.verified = end;", left)
    return src[:left] + """    function votes(bytes32 head, uint32 start, bytes32[] calldata pages, bytes calldata payload)
        external live returns (uint32 end)
    {
        Batch storage b = batches[head];
        if (b.verified != start) revert BadSequence();
        (uint32[] memory indices, bytes[] memory signatures) = Slices.open(b.commitment,b.count,start,pages,payload);
        end = start + uint32(signatures.length);
        b.checkedWeight += _verify(b.parent,indices,signatures);
""" + src[right:]


def build(work, size):
    dest = Path(work).resolve()
    check(size in VERSIONS and not dest.exists() and not dest.is_relative_to(ROOT), "expected new private directory")
    if size == 1000:
        _original(dest)
        base = dest / "research/thousand_link/ThousandLink.sol"
    else:
        generate(dest, size)
        base = dest / "research/many_link/ManyLink.sol"
    target = dest / "research/slice_link"
    target.mkdir()
    (target / "Slices.sol").write_bytes((HERE / "Slices.sol").read_bytes())
    link = base.with_name("SliceLink.sol")
    link.write_text(_adapt(base.read_text(), base.stem, size), newline="\n")
    subprocess.run(["forge", "fmt", str(link)], cwd=dest, stdin=subprocess.DEVNULL, check=True)
    subprocess.run(["forge","build","--offline","--no-cache","-j","2",str(link)],
                   cwd=dest, stdin=subprocess.DEVNULL, check=True)
    out = dest / "work/foundry-out"
    artifact = json.loads((out / "SliceLink.sol/SliceLink.json").read_bytes())
    runtime = len(bytes.fromhex(artifact["deployedBytecode"]["object"][2:]))
    init = len(bytes.fromhex(artifact["bytecode"]["object"][2:]))
    print(size, "SliceLink init", init, "runtime", runtime, flush=True)
    check(runtime <= 24576 and init+640 <= 49152, "contract size")
    selectors = {k.split("(")[0]: v for k,v in artifact["methodIdentifiers"].items()}
    expected = dict(SELECTORS, votes=keccak(b"votes(bytes32,uint32,bytes32[],bytes)")[:4].hex())
    check(expected.items() <= selectors.items(), "wrong selectors")
    return out
