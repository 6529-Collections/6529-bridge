"""Group pinned measurements by execution route and compare the identical V33 inputs."""

import json
import sys

from research.r20_large_meter.meter import BLOCK, LIMIT, ROOT, check, m, priority

from .meter import save
from .source import CASES, OUT, checked

PRIOR = "d75ee90ebc2ae36fbabd705582454448e88305c72ac923518c363239366d9770"
RECEIPTS = "69905f34ae2d6aeaef5964dcd81d482b006abd50feb2b3cffeeb339c231867b7"


def prior(report, bills):
    root = ROOT / "meter33-first"
    old = json.loads(checked(root, "comparison.json", PRIOR))
    raw = json.loads(checked(root, "result.json", RECEIPTS))
    check(old["program"] == raw["program"] == m.REV and old["result"] == RECEIPTS
          and raw["chain"] == 31337 and raw["blockLimit"] == BLOCK, "prior model")
    for current, previous in zip(report["checks"], old["history"], strict=True):
        check(all(current[k] == previous[k] for k in ("slot", "roster", "root", "target"))
              and current["last"] == previous["support"]
              and current["credits"] == previous["credited"]
              and current["tally"][1:] == previous["denominator"], "prior claim")
    fields = ("name", "origin", "to", "nonce", "gasLimit", "refused", "inputBytes", "inputKeccak")
    check(len(bills) == len(raw["calls"]) == 80, "paired calls")
    for before, after in zip(raw["calls"][14:], bills[14:], strict=True):
        check(all(before[k] == after[k] for k in fields), "different input after deployment")
    changes = {}
    for name, now in report["costs"].items():
        if name in old["costs"]:
            prior = old["costs"][name]
        elif name in ("deployment", "afterSetup"):
            prior = old["deployments" if name == "deployment" else name]
        else:
            continue
        changes[name] = {key: now[key] - prior[key] for key in
                         ("bytes", "prague", "amsterdam", "amsterdamPeak", "stateGas")}
    return dict(previous=PRIOR, receipts=RECEIPTS, matchedInputs=66, change=changes)


def compare(pins):
    priority()
    check(pins.keys() == CASES.keys(), "incomplete pins")
    summary = dict(model=m.REV, chain=31337, blockLimit=BLOCK, limit=LIMIT, audits=pins, cases={})
    same = {}
    for label in CASES:
        data = json.loads(checked(OUT, label + ".audit.json", pins[label]))
        receipt = json.loads(checked(OUT, label + ".result.json", data["result"]))
        check(data["program"] == receipt["program"] == m.REV and data["case"] == label,
              "different interpreter")
        n = data["seats"]
        costs = data["costs"]
        passages = [{k:x[k] for k in ("digest", "scope", "slot", "root", "target", "last",
                     "tally", "roster", "credits", "primaries")} for x in data["checks"]]
        final = data["publications"][-1]
        common = dict(build=data["build"], bootstrap=data["bootstrap"], passages=passages,
                      initial=costs["initial"], commitment=final["commitment"], root=final["root"])
        check(common == same.setdefault(n, common), "unequal signed input, threshold or observation")
        if label == "direct256":
            summary["directV33"] = prior(data, receipt["calls"])
        summary["cases"][label] = dict(
            seats=n, stops=data["stops"], probes=data["probes"], source=data["source"],
            result=data["result"], publications=data["publications"], costs=costs,
            terminal={k:v for k,v in data["checks"][-1].items() if k != "marks"},
        )
        print(label, *(costs[k]["amsterdam"] for k in
                        ("initial", "afterSetup", "success", "refusals", "final", "delivery", "duplicate")),
              costs["afterSetup"]["amsterdamPeak"], costs["success"]["bytes"])
    summary["common"] = {n:{k:v for k,v in d.items() if k != "passages"} for n,d in same.items()}
    print(summary["directV33"]["change"])
    print(save("comparison.json", summary))


if __name__ == "__main__":
    compare(dict(arg.split("=") for arg in sys.argv[1:]))
