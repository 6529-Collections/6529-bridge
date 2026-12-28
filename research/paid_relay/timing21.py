"""Check the returning worker's run, the two independent delivery clocks and the auction."""
import argparse
import json
from pathlib import Path

from research.indexed.compile_lab import check, verified
from .earlier21 import compare
from .timing20 import EVIDENCE, HERE, SHA, compact, measured_summary, validate

REPEAT = HERE / "repeat21.json"
REPEAT_SHA = "59a3eaa643c1a67da95e080702647000e8aa280fe480762194175b0f93dffad8"
RECEIPTS = HERE / "updates21.json"
RECEIPTS_SHA = "9bf48989f45864c235e2316364729243e13de717ef281e3cfd77041dda9abb5d"


def summary(data, receipts):
    report = validate(data, returning=True)
    verified(HERE / "repeat304.bin", report["proofSha256"])
    first = json.loads(verified(EVIDENCE, SHA))
    check(first["jobsSha256"] == data["jobsSha256"] and len(data["hits"]) == 64, "plan")
    baseline = measured_summary(data, report, report["returningUs"])
    update = data["atomic"]
    require = ("proofSha256", "callSha256", "callBytes", "floor", "paidGas")
    row = receipts["16"]["runs"]["returning"]
    check(all(update[k] == row[k] for k in require), "atomic receipt")
    check(row["proofSha256"] == report["proofSha256"] and row["floor"] <= row["paidGas"], "proof")
    check(update["completionLagUs"] >= 0 and update["packUs"] > 0 and
          update["receiptElapsedUs"] >= report["returningUs"] + update["completionLagUs"] + update["packUs"],
          "completion clock")
    baseline.update(atomic=update, schedules=compare(data["update"]["readyElapsedUs"]),
                    freshJobs=len(data["rows"]))
    return baseline


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, help="Check the original worker directory too")
    args = parser.parse_args()
    evidence = json.loads(verified(REPEAT, REPEAT_SHA))
    if args.run:
        current = compact(args.run, returning=True)
        check(all(evidence[k] == v for k, v in current.items()), "different run")
    print(json.dumps(summary(evidence, json.loads(verified(RECEIPTS, RECEIPTS_SHA))), indent=2))
