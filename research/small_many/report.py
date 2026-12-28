"""Rebuild setup inputs and pin the exact large modular journal and sources."""

import json
from pathlib import Path
from sys import argv

from reader.codec import check
from research.wide_small_prefix.pages import pages, tree, weight_pages
from research.thousand_delivery.profiles import Trial
from research.many_prefix.source import package
from research.ordered_roles.install import permutation
from tools.r19.sepolia import ROOT, calldata
from .audit import audit, sha
from .space import guard, budget
from .install import inputs, chunks


def read(path):
    return json.loads(path.read_bytes())


def report(root, archive, n):
    root = root.resolve(strict=True)
    budget(root, 3)
    guard(root)
    work = root / f"n{n}"
    controls = root / f"checks{n}.json"
    prefix = root.parent / f"wide-small-prefix/n{n}/work/foundry-out"
    roles = root / f"b{n}/work/foundry-out"
    link = root.parent / f"small-many-link/n{n}/work/foundry-out"
    reader = root.parent / "small-facts/final/out"
    output = root / f"summary{n}.json"
    result = read(work / "result.json")
    trace = [json.loads(line) for line in (work / "calls.jsonl").read_bytes().splitlines()]
    history = read(controls)
    trial = Trial(n, True)
    _, old, new, _ = package(archive, n)
    weights = tuple(row[-1] for row in new)
    verified = audit(work, trial, trial.package(archive), weights)
    check(verified == read(work / "audit.json"), "different receipt audit")
    check(history["prefixCalls"] == (140 if n == 2000 else 275) and history["manifest"] == result["manifest"]
          and (history["proposals"], history["reveals"], history["votes"]) == (41, 41, 5 * n - 1)
          and len(history["refused"]) == 60, "different full duty checks")
    receipts = history["receipts"]
    failed_at, = [i for i, r in enumerate(receipts) if not r["accepted"]]
    failed, recovery = receipts[failed_at:failed_at + 2]
    check(failed["action"] == recovery["action"] == "ManyDuties.complete" and failed["seat"] == 1
          and recovery["accepted"] and recovery["seat"] == 2,
          "missing registration recovery")

    locations = {
        prefix: "NativeBody SigCheck NativeEvidence PriorHistory ShortProofs SignedFrames PrefixStage DutyView BlsWindow SeatBook",
        roles: "RoleProof ManyDuties",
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
    window, duties = (read(artifacts[name]) for name in ("BlsWindow", "ManyDuties"))

    def exact(index, artifact, method, *args):
        check(calldata(artifact, method, *args) == trace[index]["input"], f"different {method} at {index + 1}")

    for index, (offset, data, proof) in enumerate(pages(old, 20746, tree(old, 20746)[0]), 10):
        exact(index, window, "openRoster", 20746, offset, data, proof)
    update = history["prefixCalls"] - (n + 31) // 32
    for index, (offset, data, proof) in enumerate(weight_pages(old, new, tree(new, 20747)[0]), update):
        exact(index, window, "openRoster", 20747, offset, data, proof)
    table, proof, _ = inputs(archive, n)
    materials = list(chunks(table))
    start = history["prefixCalls"]
    exact(start + 2, duties, "startVerifier", native.read_bytes())
    for i, (_, data) in enumerate(reversed(materials)):
        exact(start + 3 + i, duties, "publish", data)
    register = start + 3 + len(materials)
    exact(register, duties, "register", [digest for digest, _ in materials], proof)
    for index, page in enumerate(reversed(range(len(table.pages))), register + 1):
        exact(index, duties, "openPage", page, table.pages[page])
    exact(register + 1 + len(table.pages), duties, "complete", permutation(table.pages))

    base = Path(__file__).resolve().parents[1]
    sources = {p.relative_to(base).as_posix(): sha(p)
               for module in ("wide_small_prefix", "small_many", "small_pages", "small_link", "small_many_link", "small_facts")
               for p in (base / module).glob("*") if p.suffix in (".py", ".sol")}
    pins = {name: sha(work / name) for name in ("calls.jsonl", "result.json", "audit.json")}
    summary = dict(sources=sources, journal=pins, dutyChecksSha256=sha(controls), split=verified["split"],
                   artifactSha256=result["artifactSha256"], runtimeSha256=result["runtimeSha256"],
                   roles={p.name: sha(p) for p in (roles.parents[1] / "research/small_many").glob("*.sol")},
                   updateSha256=verified["successfulInputSha256"], comparisonSha256=verified["baselineSha256"])
    check(len(summary["roles"]) == 4, "missing generated sources")
    budget(root, 1)
    with output.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(summary, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(sha(output))


if __name__ == "__main__":
    report(Path(argv[2]), Path(argv[3]), int(argv[1]))
