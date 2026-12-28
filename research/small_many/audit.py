"""Check the new setup sequence and reuse the original signed-delivery audit."""

from hashlib import sha256
import json
from pathlib import Path

from reader.codec import check
from research.shs_quorum.report import reconcile, totals
from research.thousand_delivery.audit import frames, handoff, floor, reason_for
from research.thousand_delivery.__main__ import REFUSALS
from tools.r19.daily_cost import hx
from tools.r19.sepolia import raw

from research.small_pages.audit import SEALED


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def audit(work, trial, data, weights):
    work = Path(work)
    n = trial.seats
    summary = work.parent.parent / "ordered-delivery/summary.json"
    check(sha(summary) == SEALED, "changed comparison run")
    reference = json.loads(summary.read_bytes())[str(n)]
    report = json.loads((work / "result.json").read_bytes())
    calls = (work / "calls.jsonl").read_bytes()
    expected = {
        "selected": reference["E"], "target": reference["T"], "terminal": reference["H"],
        "state": reference["state"], "manifest": reference["manifest"], "companionSha256": reference["companion"],
        "linkSha256": reference["evidence"], "omitted": reference["omitted"],
        "absentWeight": reference["absentWeight"], "weights": reference["nativeWeights"],
        "late": reference["late"], "score": 36, "raters": 1, "size": 32, "profile": trial.version, "seats": n,
        "sliced": True, "callsSha256": sha256(calls).hexdigest(),
    }
    check(all(report[key] == value for key, value in expected.items()), "different reference evidence")
    check(report["linkSha256"] == sha256(data["evidence"]).hexdigest()
          and report["terminal"] == hx(data["roots"][320]) and report["absentWeight"] == weights[data["omitted"]],
          "different signed inputs")
    rows = report["receipts"]
    trace = [json.loads(line) for line in calls.splitlines()]
    owners = {}
    for i, (row, tx) in enumerate(zip(rows, trace, strict=True), 1):
        reconcile({k: v for k, v in row.items() if k != "events" or "recipient" in row}, tx, i)
        check(owners.setdefault(row["seat"], row["sender"]) == row["sender"]
              and int(tx["gas"], 16) <= 16000000 and len(raw(tx["input"])) <= 125000, "sender or cap")
    check(len(set(owners.values())) == 3, "missing second relay")
    metrics = report["metrics"]
    offset = 0
    for key in ("prefix", "enrollment", "reader"):
        group = rows[offset:offset + metrics[key]["calls"]]
        check(group and all(r["accepted"] for r in group) and totals(group) == metrics[key], "setup failed")
        names = [r["action"] for r in group]
        if key == "prefix":
            check(names.count("BlsWindow.complete") == 1 and names.count("BlsWindow.openRoster") == 2 * ((n + 31) // 32)
                  and names.count("BlsWindow.publish") == (n == 4096)
                  and "ShortProofs" in report["addresses"] and "BlsWindow.relay" not in names, "wrong old proof")
        if key == "enrollment":
            check(names == ["RoleProof.constructor", "ManyDuties.constructor", "ManyDuties.startVerifier",
                            *(["ManyDuties.publish"] * ((n + 127) // 128)), "ManyDuties.register",
                            *(["ManyDuties.openPage"] * ((n + 39) // 40)), "ManyDuties.complete"],
                  "wrong role installation")
        if key == "reader":
            check("SliceLink.constructor" in names and names[-2:] == ["StateFacts.constructor", "QuorumRead.constructor"],
                  "missing consumer")
        offset += len(group)
    success = [r for r in rows[offset:] if r["accepted"]]
    failed = [r for r in rows[offset:] if not r["accepted"]]
    votes = [r for r in success if "offset" in r]
    begin = [r for r in success if "offset" not in r]
    for group, key in ((success,"update"), (failed,"refusals"), (votes,"voting"), (begin,"frames")):
        check(totals(group) == metrics[key], "incorrect costs")
    check(len(begin) == 10 and sum(r["checked"] for r in votes) == 9 * (n // 8) - 1 and
          max(r["gas"] for r in success) == metrics["maxGas"] and
          max(r["size"] for r in success) == metrics["maxBytes"], "incomplete update")
    check([r["action"] for r in failed] == list(REFUSALS)
          and all(reason_for(trial, r["action"]) == r["expectedError"] for r in failed)
          and rows[-1] == failed[-1] and failed[-1]["seat"] != success[-1]["seat"]
          and failed[-1]["calldata"] == success[-1]["calldata"], "different refusals")
    actions = frames(success, trace, report, data, trial, weights)
    handoff(report["handoff"], success, actions, data)
    tail = {k: v for k, v in report["handoff"].items() if k != "rebuildMs"}
    update = sha256(b"".join(raw(r["calldata"]) for r in success)).hexdigest()
    check(tail == reference["handoff"] and update == reference["update"], "changed signed delivery")
    setup = rows[:offset]
    deploy = [r for r in setup if r["action"].endswith(".constructor") or ".start" in r["action"]]
    by_phase = {
        "deployments": totals(deploy),
        "predecessor": totals([r for r in setup if r not in deploy and r["action"].startswith("BlsWindow.")]),
        "roles": totals([r for r in setup if r not in deploy and r["action"].startswith("ManyDuties.")]),
        "update": totals(success), "controls": totals(failed), "success": totals(setup + success), "all": totals(rows)
    }
    for key in ("gas", "inputBytes", "calls"):
        check(sum(by_phase[group][key] for group in ("deployments","predecessor","roles","update"))
              == by_phase["success"][key], "unclassified phase")
    return dict(**expected, bootstrap=report["bootstrap"], successfulInputSha256=update, handoff=tail, metrics=metrics,
                split=by_phase, duplicateGas=failed[-1]["gas"], signatures=17 + 9 * (n // 8), updateFloor=sum(map(floor,success)),
                voteFloor=sum(map(floor,votes)), voteCallsAtFloor=sum(floor(r) == r["gas"] for r in votes),
                resultSha256=sha(work / "result.json"), peakGas=max(r["gas"] for r in rows),
                peakBytes=max(r["size"] for r in rows), baselineSha256=SEALED)
