"""Read the standard call journals and separate setup, deployment and recurring costs."""
from collections import defaultdict
import json
from pathlib import Path
import sys

from reader.codec import check
from research.shs_quorum.report import totals
from .__main__ import budget, digest, guard, Ordered

DEPLOY = {"BlsWindow.startBook", "BlsWindow.startProofs"}


def split(rows, seat_count, counts):
    groups = defaultdict(list)
    first, second = counts["prefix"]["calls"], counts["enrollment"]["calls"]
    setup = first + second + counts["reader"]["calls"]
    for i, row in enumerate(rows):
        call = row["action"]
        if not row["accepted"]:
            part = "controls"
        elif i >= setup:
            part = "update"
        elif call.endswith(".constructor") or call in DEPLOY:
            part = "deployments"
        elif i < first:
            part = "predecessor"
        else:
            check(i < first + second, "unexpected reader action")
            part = "roles"
        groups[part].append(row)
    check(len(groups["deployments"]) == 7 and len(groups["controls"]) == 21, "missing calls")
    result = {name: totals(group) for name, group in groups.items()}
    result["success"] = totals([r for r in rows if r["accepted"]])
    result["all"] = totals(rows)
    for key in ("calls", "inputBytes", "gas"):
        check(result["success"][key] == sum(counts[group][key] for group in
              ("prefix", "enrollment", "reader", "update")), "different successful total")
    check(result["update"] == counts["update"] and result["controls"] == counts["refusals"], "changed costs")
    return result


def report(root, seats):
    trial = Ordered(seats, True)
    path = root / f"n{seats}"
    row = json.loads((path / "result.json").read_bytes())
    summary = json.loads((path / "audit.json").read_bytes())
    check(digest(path / "calls.jsonl") == row["callsSha256"], "different calls")
    source = Path(__file__).parents[1] / "thousand_delivery" / f"measurements-{seats}.json"
    candidates = [r for r in json.loads(source.read_bytes()) if r["profile"] == trial.version
                  and r["handoff"]["stopped"] == row["handoff"]["stopped"]]
    check(len(candidates) == 2, "missing comparison")
    for reference in candidates:
        for field in ("state", "selected", "target", "manifest", "linkSha256", "omitted", "absentWeight",
                      "weights", "late", "size", "handoff", "signatures", "successfulInputSha256"):
            check(summary[field] == reference[field], "different baseline " + field)
    base, = [c for c in candidates if c["companionSha256"] == row["companionSha256"]]
    parts = split(row["receipts"], seats, row["metrics"])
    weights = row["weights"]
    above = (2 * weights["37"]) // 3 + 1
    check(min(weights["38"], weights["39"]) >= above and weights["38"] + row["late"]["312"]
          + row["absentWeight"] == weights["37"] == weights["39"] + row["late"]["320"], "wrong weights")
    check(row["score"] == 36 and row["raters"] == 1, "different NIC")
    by_name = defaultdict(list)
    for r in row["receipts"]:
        by_name[r["action"]].append(r)
    comparison = {}
    for ref in candidates:
        metrics = ref["metrics"]
        old = sum(metrics[k]["gas"] for k in ("prefix", "enrollment", "reader", "update"))
        comparison["compact" if ref["companionSha256"] else "full"] = dict(
            success=old, update=metrics["update"]["gas"], savings=old - parts["success"]["gas"],
            updateSavings=metrics["update"]["gas"] - parts["update"]["gas"])
    pins = {name: digest(path / name) for name in ("calls.jsonl", "result.json", "audit.json")}
    pins[source.name] = digest(source)
    return dict(seats=seats, digests=pins, artifacts=row["artifactSha256"], code=row["runtimeSha256"],
                companion=row["companionSha256"], evidence=row["linkSha256"], update=summary["successfulInputSha256"],
                bootstrap=row["bootstrap"], manifest=row["manifest"], E=row["selected"], T=row["target"],
                H=row["terminal"], state=row["state"], nativeWeights=weights, minimum=above, late=row["late"],
                omitted=row["omitted"], absentWeight=row["absentWeight"], signatures=summary["signatures"],
                handoff=summary["handoff"], NIC=row["score"], raters=row["raters"], split=parts,
                priorCosts=base["metrics"], comparison=comparison,
                methods={name: totals(rows) for name, rows in by_name.items()},
                peakGas=max(r["gas"] for r in row["receipts"]), peakBytes=max(r["size"] for r in row["receipts"]),
                replayGas=summary["duplicateGas"])


def main(root):
    root = Path(root).resolve(strict=True)
    budget(root, 1 << 20)
    guard(root)
    base = Path(__file__).parents[1]
    sources = ["ordered_delivery/__main__.py", "ordered_delivery/report.py", "thousand_delivery/__main__.py",
               "thousand_delivery/profiles.py", "thousand_delivery/audit.py", "thousand_delivery/resume.py",
               "ordered_roles/install.py", "reweight_prefix/replay.py", "slice_link/wire.py"]
    result = {"sources": {name: digest(base / name) for name in sources}}
    for n in (1000, 2000, 4096):
        r = report(root, n)
        print(n, r["split"], r["comparison"])
        result[str(n)] = r
    output = root / "summary.json"
    with output.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
    print(digest(output))


if __name__ == "__main__":
    main(sys.argv[1])
