"""Check the first 140 or 275 records from the independent Amsterdam run. Read-only cross-check, not a fork runner."""
import json
from hashlib import sha256

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.daily_cost import hx
from tools.r19.sepolia import raw

from .input import ROOT, SIZE, WORK
from .build import capacity

MODEL = ROOT.parent / "fork-model/small-pages"
TESTS = {
    2000: ("2k01", 140, "eaf20b1519d3894ed464e32626caf0f0875cb5c3304968d5bf82a90a404cf768",
           "010f77ff511b85fb2e49a382aa3ada1eb545844863d6f40f92b33189b3e4ed89"),
    4096: ("4k01", 275, "67958e0f819d3f94160f1a3d76c011f21b36f57cb684987c685b8ce59214d26a",
           "f729cadae26052974918997ae3c77638614c61b7b8fea88e42b322b87d069027"),
}
PROFILE, COUNT, PIN, CALLS = TESTS[SIZE]
REF = MODEL / f"run{PROFILE}"
LIMIT = 16_000_000


def evidence():
    data = (MODEL / f"pins{PROFILE}.json").read_bytes()
    check(sha256(data).hexdigest() == PIN, "manifest")
    manifest = json.loads(data)
    source = (ROOT.parent / f"small-many/n{SIZE}/calls.jsonl").read_bytes()
    check(sha256(source).hexdigest() == manifest["sha256"]["calls.jsonl"], "combined journal")
    journal = (WORK / "calls.jsonl").read_bytes()
    check(sha256(journal).hexdigest() == CALLS,
          "prefix journal")
    mode = json.loads((REF / "inputs.json").read_bytes())
    check(mode["fork"] == "amsterdam" and mode["chain"] == 31337, "mode")
    before = mode["initial"]
    result = json.loads((WORK / "result.json").read_bytes())
    for name, file_hash in result["artifactSha256"].items():
        check(manifest["artifacts"][name]["sha256"] == file_hash, "different artifact")
    bills = []
    for i, (a, b) in enumerate(zip(journal.splitlines(), source.splitlines()[:COUNT], strict=True), 1):
        a, b = json.loads(a), json.loads(b)
        for key in ("action", "from", "input", "to", "created", "gasUsed", "logHash", "success"):
            check(a[key] == b[key], "different " + key)
        record = json.loads((REF / f"step-{i:03}.json").read_bytes())
        check(record["index"] == i and record["before"] == before and record["abiLogs"] == a["logHash"], "chain or logs")
        before = record["after"]
        bill = record["bill"]
        check(bill["name"] == a["action"] and bill["origin"] == a["from"] and bill["to"] == (a["created"] or a["to"])
              and bill["inputKeccak"] == hx(keccak(raw(a["input"]))) and bill["mockValueWei"] == 0
              and bill["refused"] is None and a["success"] and bill["gasLimit"] == LIMIT, "receipt")
        growth = bill["runtimeBytes"] + 120 * bill["newAccounts"] + 64 * bill["newSlots"]
        check(1530 * growth == bill["stateGas"] and bill["preRefund"] == bill["stateGas"] + bill["executionBeforeFloor"]
              and bill["preRefund"] < LIMIT and bill["gasUsed"] < LIMIT, "state charge")
        if a["created"]:
            name = a["action"].split(".")[0]
            check(record["observation"]["runtime"]["sha"] == result["runtimeSha256"][name], "runtime")
        if i == mode["inputs"]["finish"]:
            pin, num = {
                2000: ("bb3fc1dbaa099b18934aab72dd94675d4c67991b7191e7df63212737fb0cff61", 23),
                4096: ("67b4c3ae57dda643406730deb9847c95ed3724a2f0bdd664286ce8ecf01e7644", 43)
            }[SIZE]
            reference = (MODEL.parent / f"ordered/n{SIZE}-a1/step-{num:03}.json").read_bytes()
            check(sha256(reference).hexdigest() == pin, "different previous publication")
            old = json.loads(reference)["observation"]
            new = record["observation"]
            check(all(new[k] == old[k] for k in ("height","slot","latest","head","grantPin")), "different authority")
            roots = result["roots"]
            check((new["plan"], new["bootstrap"], new["authorized"]) ==
                  (roots["plan"], roots["anchor"], roots["roster"]), "different old or new root")
        if SIZE == 4096 and i == mode["inputs"]["completed"]:
            check(record["observation"]["beforeAuthorization"] == hx(bytes(32)) and bill["logs"] == 0,
                  "premature authority")
        bills.append(bill)
    check(len(bills) == COUNT, "prefix count")
    return bills


def summary(bills):
    parts = {}
    groups = (SIZE + 31) // 32
    first = 10 + groups
    last = first + (3 if SIZE == 2000 else 7)
    phases = [
        ("setup", 0, 10), ("oldRoster", 10, first), ("prepare", first, first+1),
        ("resume", first+1, last), ("complete", last, last+1),
        ("incomingRoster", COUNT-groups, COUNT), ("all", 0, COUNT),
    ]
    if SIZE == 4096:
        phases.append(("publish", last+1, last+2))
    for name, start, end in phases:
        rows = bills[start:end]
        item = {key:sum(row[key] for row in rows) for key in (
            "gasUsed", "stateGas", "executionBeforeFloor", "inputBytes", "runtimeBytes", "newAccounts", "newSlots")}
        item.update(calls=len(rows), maxCharged=max(row["gasUsed"] for row in rows),
                    maxPreRefund=max(row["preRefund"] for row in rows))
        parts[name] = item
    return parts


if __name__ == "__main__":
    capacity()
    found = summary(evidence())
    data = json.dumps(found, indent=2)
    print(data)
    target = WORK / "eels-summary.json"
    if target.exists():
        check(json.loads(target.read_bytes()) == found, "changed result")
    else:
        target.write_text(data + "\n")
