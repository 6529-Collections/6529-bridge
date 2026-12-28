"""Check the first 76 records from the independent Amsterdam run. Read-only cross-check, not a fork runner."""
import json
from hashlib import sha256

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.daily_cost import hx
from tools.r19.sepolia import raw

from .input import ROOT
from .build import capacity

MODEL = ROOT.parent / "fork-model/small-pages"
REF = MODEL / "run01"
LIMIT = 16_000_000


def evidence():
    data = (MODEL / "manifest01.json").read_bytes()
    check(sha256(data).hexdigest() == "14d818f5102a9d799c8a9e7f3fc2ff73c7bd7849c88253bb6d1dab69d176dc80", "manifest")
    manifest = json.loads(data)
    source = (ROOT.parent / "small-pages/n1000/calls.jsonl").read_bytes()
    check(sha256(source).hexdigest() == manifest["sha256"]["calls.jsonl"], "combined journal")
    journal = (ROOT / "calls.jsonl").read_bytes()
    check(sha256(journal).hexdigest() == "5d1fae07a6d5ed98d233dd2327d63a9f81a912b138e0f4d01d050c8790dc0a07",
          "prefix journal")
    mode = json.loads((REF / "inputs.json").read_bytes())
    check(mode["fork"] == "amsterdam" and mode["chain"] == 31337, "mode")
    before = mode["initial"]
    result = json.loads((ROOT / "result.json").read_bytes())
    for name, file_hash in result["artifactSha256"].items():
        check(manifest["artifacts"][name]["sha256"] == file_hash, "different artifact")
    bills = []
    for i, (a, b) in enumerate(zip(journal.splitlines(), source.splitlines()[:76], strict=True), 1):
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
        bills.append(bill)
    check(len(bills) == 76, "prefix count")
    return bills


def summary(bills):
    parts = {}
    for name, start, end in (
        ("setup", 0, 10), ("oldRoster", 10, 42), ("prepare", 42, 43), ("complete", 43, 44),
        ("incomingRoster", 44, 76), ("all", 0, 76),
    ):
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
    target = ROOT / "eels-summary.json"
    if target.exists():
        check(json.loads(target.read_bytes()) == found, "changed result")
    else:
        target.write_text(data + "\n")
