"""Compare the two pinned call schedules while keeping deployment and recovery separate."""

import json
import sys

from research.r20_large_meter.meter import check, m, priority

from .meter import save
from .source import OUT, checked
from .unit36 import PINS, baseline


def compare(name, digest):
    old, prior = baseline(name)
    data = json.loads(checked(OUT, name + ".audit.json", digest))
    receipts = json.loads(checked(OUT, name + ".result.json", data["result"]))
    seats, _, build, artifact, summary, source, route, pin = PINS[name]
    check((data["build"], data["artifact"], data["summary"], data["source"])
          == (build, artifact, summary, source), "profile")
    check(old["program"] == data["program"] == m.REV
          and old["bootstrap"] == data["bootstrap"]
          and data["seats"] == old["seats"] == seats
          and data["case"] == name and data["stops"] == [8]
          and data["counts"] == old["counts"]
          and len(data["checks"]) == len(old["checks"]) == 22, "paired benchmark")
    for a, b in zip(old["checks"], data["checks"], strict=True):
        check(all(a[k] == b[k] for k in ("digest", "slot", "root", "roster", "credits",
                                          "tally", "primaries", "target", "last")),
              "different signed links")
    before, after = old["publications"][-1], data["publications"][-1]
    check(before["root"] == after["root"] and before["commitment"] != after["commitment"],
          "unexpected versioned observation")
    # Every post-creation input is identical in the 256 pair. The 1024 pair
    # compares different schedules over identical signed links.
    if seats == 256:
        for a,b in zip(prior["calls"][14:], receipts["calls"][14:], strict=True):
            check(all(a[k] == b[k] for k in ("inputKeccak","origin","nonce","to","name","refused")),
                  "direct inputs")
    rows = {}
    for phase in ("deployment", "enrollment", "initial", "handovers", "final", "delivery",
                  "duplicate", "afterSetup", "success", "refusals"):
        a, b = old["costs"][phase], data["costs"][phase]
        diff = {k: b[k] - a[k] for k in ("count","bytes","prague","amsterdam","amsterdamPeak",
                                         "stateGas","execution","floorUplift","refund")}
        rows[phase] = dict(previous=a, current=b, delta=diff)
    return dict(previous=route, current=name, pairedDirect=seats == 256, previousAudit=pin,
                currentAudit=digest, priorHead=before, currentHead=after, costs=rows)


if __name__ == "__main__":
    priority()
    pins = dict(item.split("=") for item in sys.argv[1:])
    check(pins.keys() == PINS.keys(), "incomplete profiles")
    results = {k:compare(k, v) for k,v in pins.items()}
    for k, profile in results.items():
        for p in ("deployment","final","afterSetup","success","refusals"):
            c = profile["costs"][p]
            print(k, p, c["current"]["amsterdam"], c["delta"]["amsterdam"], c["delta"]["bytes"])
    print(save("unit36.comparison.json", results))
