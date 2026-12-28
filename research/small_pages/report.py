"""Rebuild setup inputs and pin the exact 1,000-seat journal and sources."""

import json
from pathlib import Path
from sys import argv

from reader.codec import check
from research.small_prefix.pages import pages, tree, weight_pages
from research.thousand_delivery.profiles import Trial
from research.thousand_prefix.source import package
from research.ordered_roles.install import permutation
from tools.r19.sepolia import ROOT, calldata
from .audit import audit, sha
from .build import guard
from .install import inputs


def read(path):
    return json.loads(path.read_bytes())


def report(work, archive, controls, prefix, roles, link, reader, output):
    guard(output)
    result = read(work / "result.json")
    trace = [json.loads(line) for line in (work / "calls.jsonl").read_bytes().splitlines()]
    history = read(controls)
    trial = Trial(1000, True)
    _, old, new, _ = package(archive)
    weights = tuple(row[-1] for row in new)
    verified = audit(work, trial, trial.package(archive), weights)
    check(verified == read(work / "audit.json"), "different receipt audit")
    check(history["prefixCalls"] == 76 and history["manifest"] == result["manifest"]
          and (history["proposals"], history["reveals"], history["votes"]) == (33, 33, 3999)
          and len(history["controls"]) == 54, "different full duty checks")
    failed, = [r for r in history["enrollment"] if not r["accepted"]]
    check(failed["action"] == "ThousandDuties.complete" and failed["seat"] == 1
          and history["enrollment"][-1]["accepted"] and history["enrollment"][-1]["seat"] == 2,
          "missing registration recovery")

    locations = {
        prefix: "NativeBody SigCheck NativeEvidence PriorHistory ShortProofs SignedFrames PrefixStage DutyView BlsWindow SeatBook",
        roles: "RoleProof ThousandDuties",
        link: "ThousandOpenings Projection StartCheck FrameCheck SliceLink",
        reader: "ProofOpening StateFacts QuorumRead",
    }
    artifacts = {name: path / (name + ".sol") / (name + ".json")
                 for path, names in locations.items() for name in names.split()}
    check({name: sha(path) for name, path in artifacts.items()} == result["artifactSha256"], "different build")
    check(set(artifacts) == set(result["addresses"])
          and set(result["runtimeSha256"]) == set(artifacts) | {"NativeShs", "TrialXmss"}, "missing runtime")
    native = ROOT / "fixtures/r19/lean-xmss/init.bin"
    check(sha(native) == result["nestedInitSha256"], "different verifier")
    window, duties = (read(artifacts[name]) for name in ("BlsWindow", "ThousandDuties"))

    def exact(index, artifact, method, *args):
        check(calldata(artifact, method, *args) == trace[index]["input"], f"different {method} at {index + 1}")

    for index, (offset, data, proof) in enumerate(pages(old, 20746, tree(old, 20746)[0]), 10):
        exact(index, window, "openRoster", 20746, offset, data, proof)
    for index, (offset, data, proof) in enumerate(weight_pages(old, new, tree(new, 20747)[0]), 44):
        exact(index, window, "openRoster", 20747, offset, data, proof)
    table, proof, _ = inputs(archive)
    exact(78, duties, "startVerifier", native.read_bytes())
    exact(79, duties, "register", table.hashes, table.heads, proof)
    for index, page in enumerate([9] + [k for k in range(25) if k != 9], 80):
        exact(index, duties, "openPage", page, table.pages[page])
    exact(105, duties, "complete", permutation(table.pages))

    base = Path(__file__).resolve().parents[1]
    sources = {p.relative_to(base).as_posix(): sha(p)
               for module in ("small_prefix", "small_pages", "small_link", "small_facts")
               for p in (base / module).glob("*") if p.suffix in (".py", ".sol")}
    pins = {name: sha(work / name) for name in ("calls.jsonl", "result.json", "audit.json")}
    summary = dict(sources=sources, journal=pins, dutyChecksSha256=sha(controls), split=verified["split"],
                   artifactSha256=result["artifactSha256"], runtimeSha256=result["runtimeSha256"],
                   roles={p.name: sha(p) for p in (roles.parents[1] / "research/small_pages").glob("*.sol")},
                   updateSha256=verified["successfulInputSha256"], comparisonSha256=verified["baselineSha256"])
    check(len(summary["roles"]) == 3, "missing generated sources")
    guard(output)
    with output.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(summary, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(sha(output))


if __name__ == "__main__":
    report(*map(Path, argv[1:]))
