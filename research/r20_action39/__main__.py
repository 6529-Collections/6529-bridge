"""Fresh replay or offline confirmation of one independently pinned run."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20_large_meter.evidence import read
from research.r20_resume.archive import CONTROLLER, payload
from tools.r19.shs_cost import hx, raw

from . import evidence as ev
from . import proofs, receiver, replay


def save(path, data):
    encoded = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
    check(len(encoded) <= 5_000_000, "oversize evidence")
    with path.open("xb") as f:
        f.write(encoded)
    return sha256(encoded).hexdigest()


def inspect(path, digest, inputs):
    """A caller separately trusts the report containing the simulation checkpoints."""
    report = replay.sealed(path / "report.json", digest)
    expected, _, run, artifact, init, _ = replay.context(*inputs)
    items = inputs[-1]
    for k, v in expected.items():
        if k != "branches":
            check(report[k] == v, "different context")
    rows = {r["number"]: r for r in run["receipts"]}
    for item, pub in zip(items, report["publications"], strict=True):
        t, b = pub["transaction"], pub["block"]
        ev.wire(b)
        n, action, reason, data, gas, sender, target = ev.transaction(t, b)
        row = rows[n]
        packet = payload(inputs[1], row)
        check(
            row["accepted"]
            and reason is None
            and row["action"] == action
            and data == row["calldata"] == pub["data"]
            and gas == row["gas"] == pub["gas"]
            and len(packet) == pub["bytes"]
            and sender == row["sender"]
            and target == CONTROLLER
            and t["receipt"]["transactionHash"] == row["tx"],
            "different publication receipt",
        )
        vote = ev.publication(t["receipt"]["logs"], item)
        check(all(pub[k] == v for k, v in vote.items()), "publication details")
    check(packet[:4] == keccak(b"advance(bytes)")[:4], "later advance")
    (link,) = read(["bytes"], packet[4:])
    for i, label in enumerate(("first", "second", "atomic")):
        branch = report["branches"][label]
        data = parse((path / (label + ".json")).read_bytes())
        atomic = i == 2
        item, other = items if i == 0 else items[::-1]
        deployment = branch["deployment"]
        check(
            branch["slot"] == item.slot
            and branch["atomic"] is atomic
            and deployment["bytes"] == len(raw(init))
            and deployment["calldata"] == hx(keccak(raw(init))),
            "receiver shape",
        )
        calls = receiver.requests(artifact, item, other, link if atomic else None)
        verified = ev.verify(
            data, expected["contracts"], item, atomic, calls, branch["tip"]
        )
        check(
            verified == branch["transactions"]
            and verified[1] == branch["success"]
            and verified[1]["from"] != branch["previewFrom"]
            and branch["recordedAt"]
            == ev.quantity(data["after"]["header"]["timestamp"]),
            "different branch measurements",
        )
    expired = parse((path / "unspent.json").read_bytes())
    check(
        ev.verify_late(
            expired, expected["contracts"], calls[1][1], report["unspent"]["tip"]
        )
        == report["unspent"],
        "expired first use",
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "build_json", "archive", "receiver_json", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--recheck", metavar="REPORT_SHA256")
    a = parser.parse_args()
    start = perf_counter()
    inputs = a.build_json, a.archive, a.receiver_json, proofs.openings(a.source)
    print("sealed seconds", round(perf_counter() - start, 3), flush=True)
    t = perf_counter()
    digest = a.recheck
    if digest is None:
        check(not a.output.exists(), "choose fresh output directory")
        record, witnesses = replay.exercise(*inputs)
        a.output.mkdir()
        for label, data in witnesses.items():
            save(a.output / (label + ".json"), data)
        digest = save(a.output / "report.json", record)
        print("replay seconds", round(perf_counter() - t, 3), flush=True)
    result = inspect(a.output, digest, inputs)
    print("verified report", digest)
    for name, trial in result["branches"].items():
        print(
            name, trial["slot"], trial["success"]["gas"], trial["success"]["dataBytes"]
        )


if __name__ == "__main__":
    main()
