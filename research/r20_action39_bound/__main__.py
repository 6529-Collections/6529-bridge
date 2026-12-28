"""Opt-in paired early checks with a separately pinned report."""

import argparse
from pathlib import Path
from time import perf_counter

from eth_hash.auto import keccak

from reader.codec import check
from research.r20_action39 import proofs, replay
from research.r20_action39.__main__ import save
from research.r20_large_meter.evidence import read
from research.r20_resume.archive import payload
from tools.r19.shs_cost import hx, raw

from . import checks, trial


def confirm(inputs, path, digest):
    report = replay.sealed(path / "report.json", digest)
    captures = replay.sealed(path / "receipts.json", report["captureSHA256"])
    context, _, run, artifact, _, _, forwarder = trial.parameters(inputs)
    check(all(report[k] == v for k, v in context.items()), "different source or helper")
    check(
        report["deployment"]["input"]
        == hx(keccak(raw(forwarder["bytecode"]["object"])))
        and report["deployment"]["bytes"] == report["guard"]["initBytes"],
        "different deployment",
    )
    (row,) = [
        x
        for x in run["receipts"]
        if x["accepted"] and x["action"] == "R20Medium.advance"
    ]
    data = payload(inputs[1], row)
    check(data[:4] == keccak(b"advance(bytes)")[:4], "advance")
    (packet,) = read(["bytes"], data[4:])
    actual = checks.compare(artifact, forwarder, inputs[-1], packet, report, captures)
    check(
        all(report[k] == v for k, v in actual.items()), "different paired measurements"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "build_json", "archive", "receiver_json", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--recheck", metavar="REPORT_SHA256")
    args = parser.parse_args()
    t = perf_counter()
    inputs = (
        args.build_json,
        args.archive,
        args.receiver_json,
        proofs.openings(args.source),
    )
    print("source seconds", round(perf_counter() - t, 3), flush=True)
    digest = args.recheck
    if digest is None:
        t = perf_counter()
        check(not args.output.exists(), "choose a fresh output directory")
        report, data = trial.exercise(inputs)
        args.output.mkdir()
        report["captureSHA256"] = save(args.output / "receipts.json", data)
        digest = save(args.output / "report.json", report)
        print("replay seconds", round(perf_counter() - t, 3), flush=True)
    result = confirm(inputs, args.output, digest)
    print("verified report", digest, "helper deployment", result["deployment"]["gas"])
    for label, row in result["paired"].items():
        print(
            label,
            row["direct"]["bytes"],
            row["direct"]["gas"],
            row["guarded"]["gas"],
            row["saved"],
        )


if __name__ == "__main__":
    main()
