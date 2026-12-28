"""Derive the annual verifier in an isolated build directory. No checkout changes."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import ROOT, replace
from research.long_slim.build import cut, roster
from research.stock_windows.origins import Y, origin

HERE = Path(__file__).resolve().parent
DELAY = "test/r19/compact/DelayedClock.sol"
HELPER = "test/r19/compact/DelayOpenings.sol"
ROSTER = "test/r19/native/NativeRoster.sol"
TYPES = "test/r19/compact/CompactLink.sol"
START = Y.start
HELPER_HASH = "3b6ac74cbdeff22eb07b11d37ed08725ecd77b5f69d1f8211ddc5583fe77b890"


def helper(source):
    source = replace(
        source,
        "        bytes[] calldata proofs\n",
        """        bytes[] calldata proofs,
        bytes32 authorityRoot,
        uint64 authorityHeight,
        bytes calldata priorAncestry
""",
    )
    anchor = "        uint64 t = parent.epoch + 1;"
    return replace(
        source,
        anchor,
        """        // A and the first certificate for this voting day are independent
        // ancestors of E. An identical root and height need only one path.
        if (authorityRoot == 0) revert BadOpening();
        if (authorityHeight == old.height) {
            if (authorityRoot != old.blockRoot || priorAncestry.length != 0) revert BadOpening();
        } else {
            if (priorAncestry.length == 0 || authorityRoot == old.blockRoot) revert BadOpening();
            // NativeHistory reads exactly network, blockRoot and height on
            // the ancestor side. All three come from the verifier's storage.
            FinalizedState memory prior;
            prior.network = old.network;
            prior.blockRoot = authorityRoot;
            prior.height = authorityHeight;
            if (!NativeHistory.verify(prior, selected, selectedFields, priorAncestry)) revert BadOpening();
        }
"""
        + anchor,
    )


def types(source):
    # DelayedClock uses only these two original ABI definitions.
    start, stop = source.index("    struct Start {"), source.index("    struct Link {")
    return (
        """// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";

library CompactLink {
"""
        + source[start:stop]
        + "}\n"
    )


def sources():
    for name, expected in json.loads((HERE / "sources.json").read_bytes()).items():
        data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == expected, "changed input " + name)
        yield name, data.decode()


def derive(work, *, profile="y"):
    genesis = origin(profile).start
    check(not work.is_symlink(), "expected a fresh directory")
    work = work.resolve()
    check(
        not work.exists() and not work.is_relative_to(ROOT),
        "choose a fresh directory outside the checkout",
    )
    work.mkdir()
    for name, source in sources():
        if name == DELAY:
            source = annual(source)
            if profile != "y":
                # The only Solidity delta is the constructor's precommitted genesis.
                source = replace(source, "0x" + START, "0x" + genesis)
        elif name == HELPER:
            source = helper(source)
        elif name == ROSTER:
            source = roster(source)
        elif name == TYPES:
            source = types(source)
        path = work / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(source.encode())


def compile_fresh(work):
    subprocess.run(
        ["forge", "build", "--root", str(work), "--offline", "-j", "2"],
        cwd=work,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    actual = {}
    for name in ("DelayOpenings", "DelayedClock", "NativeEvidence", "NativeBody"):
        path = work / "work/foundry-out" / (name + ".sol") / (name + ".json")
        artifact = json.loads(path.read_bytes())
        code = [
            bytes.fromhex(artifact[k]["object"].removeprefix("0x"))
            for k in ("bytecode", "deployedBytecode")
        ]
        actual[name] = {
            "size": [len(b) for b in code],
            "keccak": [keccak(b).hex() for b in code],
        }
        print(name, actual[name])
    return actual


def annual(source):
    source = replace(
        source,
        "0xccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427",
        "0x" + START,
    )
    source = replace(
        source,
        "0xedc23ed5ebd4d5eb4e5b71abf845e1cd855ee61dc61a9d9953133d640ca09688",
        "0x" + HELPER_HASH,
    )
    source = replace(
        source,
        "        NativeEvidence.Frame[] suffix;",
        "        NativeEvidence.Frame[] suffix;\n        bytes priorAncestry;",
    )
    source = replace(
        source,
        "        bool endorsed;",
        "        bool endorsed;\n        uint32[3] eligible;",
    )
    source = replace(
        source,
        "        if (slot >= 18 * 2880) revert BadFrame();\n        // At most 17 additional days.",
        "        if (slot > 1054152) revert BadFrame();\n        // 366 days and 72 slots.",
    )
    source = replace(
        source,
        "        uint32 version = _day(slot) - 20745;",
        "        uint32 version = _day(slot) - 20745;\n        if (version > 18) version = 18;",
    )
    source = cut(
        source,
        "    mapping(uint32 => NativeRoster.Day) private rosters;",
        "    mapping(uint64 => bytes32) private observed;",
        """    struct History {
        bytes32 root;
        bytes32[] ids;
    }

    struct Authority {
        bytes32 blockRoot;
        uint64 height;
        uint64 epoch;
    }

    mapping(uint32 => Authority) public origin;
    mapping(uint32 => History) private rosters;
""",
    )
    source = replace(
        source,
        "        authorized[20746] = accepted.rosterRoot;",
        """        authorized[20746] = accepted.rosterRoot;
        origin[20746] = Authority(accepted.blockRoot, 0, 0);""",
    )
    source = source.replace("NativeRoster.Day storage", "NativeRoster.Day memory")
    source = cut(
        source,
        "        d = rosters[day];",
        "    function _bound(",
        """        // The full authorized list must be supplied and checked on every call.
        d.install(day, root, entries);
        History storage old = rosters[day];
        if (old.root == 0) {
            old.root = root;
            old.ids = d.ids;
        } else if (old.root != root) revert BadRoster();
    }

""",
    )
    source = cut(
        source,
        "    function _participation(",
        "    function _vote(",
        (HERE / "participation.sol.in").read_text(),
    )
    source = replace(source, "d.keys[d.ids[positions[i]]]", "d.keys[positions[i]]")
    source = replace(source, "d.keys[id]", "d.key(id)")
    source = replace(
        source,
        "id, participants, s.ruleVersion",
        "id, w.eligible[s.epoch - w.t], s.ruleVersion",
    )
    source = cut(
        source,
        "    function advance(",
        "        e = _point(link.selected);",
        (HERE / "dispatch.sol.in").read_text(),
    )
    source = replace(
        source,
        "        if (next != 0 && link.parent.state.nextRosterRoot != next) revert BadRoster();",
        """        if (stage && (next == 0 || authorized[w.day + 1] != 0)) revert BadLink();
        if (next != 0 && link.parent.state.nextRosterRoot != next) revert BadRoster();
        Authority storage prior = origin[w.day];
        if (prior.epoch >= e.epoch) revert BadLink();""",
    )
    source = replace(
        source,
        "link.ancestry, link.parentProofs);",
        """link.ancestry, link.parentProofs,
                          prior.blockRoot, prior.height, link.priorAncestry);""",
    )
    source = replace(
        source, "        _participation(w.t, b, d);", "        _participation(w, b, d);"
    )
    source = replace(
        source,
        "                authorized[w.day + 1] = next;",
        """                authorized[w.day + 1] = next;
                origin[w.day + 1] = Authority(e.blockRoot, e.height, e.epoch);""",
    )
    return replace(
        source,
        "        accepted = e;",
        "        if (stage) return e;\n        accepted = e;",
    )


def build(work, *, profile="y"):
    """Return the artifact directory after checking each source and bytecode pin."""
    pins = json.loads((HERE / "build.json").read_bytes())
    if profile == "z":
        # Keep the same runtime template, helper and native contracts.
        z = json.loads((HERE / "build-z.json").read_bytes())
        pins["sources"][DELAY] = z["sourceSha256"]
        pins["contracts"]["DelayedClock"]["keccak"][0] = z["creationKeccak"]
    derive(work, profile=profile)
    work = work.resolve()
    for path, expected in pins["sources"].items():
        check(
            sha256((work / path).read_bytes()).hexdigest() == expected,
            "different generated " + path,
        )
    actual = compile_fresh(work)
    check(actual == pins["contracts"], "compiler output differs")
    check(actual["DelayOpenings"]["keccak"][1] == HELPER_HASH, "wrong openings helper")
    return work / "work/foundry-out"
