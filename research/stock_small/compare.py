"""Match the sealed ABI, deployment arguments, observation roots and checkpoints."""

import json
import sys
from hashlib import sha256

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.evidence import receipts
from tools.r19.compact import hx
from tools.r19.compact_cost import APP, FEED, RATE
from tools.r19.sepolia import raw

from .build import MODULE_PIN, MODULES
from .creation import CUT, assemble, fragment
from .run import (
    FINALITY,
    RUNTIME,
    WORK,
    checked,
    compiled,
    meter,
    original_args,
    reference,
)

DIFFERENT = {
    "block",
    "tx",
    "receiptSha256",
    "number",
    "timestamp",
    "buildMs",
    "submitMs",
    "gas",
    "dataFile",
}


def payload(path, row):
    file = f"transactions/{row['number']}.bin"
    check(row["dataFile"] == file, "transaction path")
    data = checked(path / file, row["sha256"])
    check(
        row["gas"] <= row["gasLimit"] == RATE
        and row["calldata"] == hx(keccak(data))
        and row["zero"] == data.count(0)
        and row["size"] == len(data),
        "transaction bounds",
    )
    return data


def parity(old, new):
    for k in (old.keys() | new.keys()) - DIFFERENT:
        check(
            k in old and k in new and new[k] == old[k],
            f"tx {new['number']} changed {k}",
        )
    check(
        new["number"] == old["number"] + 10
        and new["timestamp"] == old["timestamp"] + 10,
        "local clock",
    )


def verify_pins(contracts, profile, pin):
    clock = meter.CLOCKS[profile]
    feed = contracts["feed"]
    check(
        feed["runtimeHash"] == RUNTIME[profile] and feed["address"] == hx(APP),
        "unexpected controller",
    )
    check(
        contracts["helper"]
        == {
            "address": hx(FEED),
            "runtimeHash": hx(meter.HELPER),
            "runtimeBytes": 10307,
        },
        "different state helper",
    )
    check(
        pin
        == hx(
            keccak(keccak(b"6529.DelayedClock.v1") + raw(clock.start) + meter.HELPER)
        ),
        "bootstrap",
    )


def creations(path, txs, profile, contracts):
    arts = compiled(WORK / profile.upper(), profile)
    keys = [
        "piece0",
        "piece1",
        *("evidence" if k == "NativeEvidence" else k for k in MODULES),
        "helper",
        "feed",
    ]
    actual = []
    addresses = []
    for key, row in zip(keys, txs[:12], strict=True):
        item = contracts[key]
        check(
            row["status"] == 1
            and row["to"] is None
            and row["contract"] == item["address"]
            and row["runtimeHash"] == item["runtimeHash"],
            "deployment " + key,
        )
        actual.append(payload(path, row))
        addresses.append(raw(row["contract"]))
    helper = raw(arts["DelayOpenings"]["deployedBytecode"]["object"])
    check(
        actual[:2] == [fragment(helper[:CUT]), fragment(helper[CUT:])]
        and actual[10] == assemble(*addresses[:2]),
        "reconstruction",
    )
    for i, name in enumerate(MODULES, 2):
        check(
            actual[i] == raw(arts[name]["bytecode"]["object"])
            and txs[i]["runtimeHash"]
            == hx(keccak(raw(arts[name]["deployedBytecode"]["object"]))),
            name,
        )
    digests = b"".join(raw(row["runtimeHash"]) for row in txs[2:10])
    check(keccak(digests).hex() == MODULE_PIN, "module pin")
    args = (320).to_bytes(32, "big") + b"".join(
        a.rjust(32, b"\0") for a in [FEED, *addresses[2:10]]
    )
    check(
        actual[11]
        == raw(arts["DelayedClock"]["bytecode"]["object"])
        + args
        + original_args(profile),
        "ABI constructor preimage",
    )


YEAR = (
    "3454f98344215055b6c7779c334363656896391c774090ecd97f88b94acaaef8",
    "23c8e94e434810d2f4839e27db6ab44662259efd14846b82040164cda6b59dfa",
)


def original(profile, year, negative=False):
    if not year:
        return reference(profile, negative)
    check(profile == "y", "annual profile")
    base = FINALITY / "stock-recovery/day365" / ("negative" if negative else "")
    return base, json.loads(checked(base / "run.json", YEAR[int(negative)]))


def check_run(archive, work, profile, year, negative=False):
    before, old = original(profile, year, negative)
    path = work / ("negative" if negative else "")
    data = (path / "run.json").read_bytes()
    new = json.loads(data)
    check(new["bootstrap"] == old["bootstrap"] == archive["bootstrap"], "old bootstrap")
    creations(path, new["transactions"], profile, archive["contracts"])
    for report in (old, new):
        check(
            receipts(report["transactions"]) == report["receipts"], "ordered receipts"
        )
    if not negative:
        verify_pins(new["contracts"], profile, new["bootstrap"])
        for who, which in [(old, profile), (new, "z" if profile == "y" else "y")]:
            try:
                verify_pins(who["contracts"], which, who["bootstrap"])
            except ValueError:
                pass
            else:
                raise ValueError("wrong code pin accepted")
        for k in (
            "slot",
            "tipSha256",
            "indexSha256",
            "inputs",
            "historySha256",
            "days",
            "route",
            "terminal",
            "controls",
        ):
            check(new[k] == old[k], k)
        for k in ("after", "nextEpoch"):
            check(new["takeover"][k] == old["takeover"][k], k)
    for a, b in zip(old["transactions"][:2], new["transactions"][10:12], strict=True):
        for k in ("contract", "status", "logs", "nonce", "sender"):
            check(a[k] == b[k], "setup " + k)
    calls = new["transactions"][12:]
    for a, b in zip(old["transactions"][2:], calls, strict=True):
        parity(a, b)
        check(payload(before, a) == payload(path, b), "changed calldata")
    return {
        "runSha256": sha256(data).hexdigest(),
        "transactions": len(calls),
        "storageChecks": sum("storageBeforeAndAfter" in t for t in calls),
        "events": sum(len(t["logs"]) for t in calls),
        "receiptRoot": new["receipts"]["orderedSha256"],
    }


def compare(work, profile, year=False):
    archive = json.loads((work / "run.json").read_bytes())
    _, old = original(profile, year)
    if year:
        check(
            archive["archiveSha256"] == YEAR[0] and archive["days"] == 365,
            "yearly reference",
        )
    result = {
        "profile": profile,
        "bootstrap": archive["bootstrap"],
        "runtime": archive["contracts"]["feed"]["runtimeHash"],
        "terminal": {k: archive["terminal"][k] for k in ("height", "epoch", "root")},
        "main": check_run(archive, work, profile, year),
        "negative": check_run(archive, work, profile, year, True),
        "baseline": {
            k: old[k] for k in ("setup", "success", "duplicates", "missingAuthority")
        },
        "measured": {
            k: archive[k]
            for k in ("setup", "success", "duplicates", "missingAuthority")
        },
    }
    print(profile, result["main"], result["negative"])
    return result


if __name__ == "__main__":
    y, z, name = sys.argv[1:]
    output = WORK / name
    check(
        output.resolve().parent == WORK and not output.exists(), "fresh comparison file"
    )
    if y == "--year":
        result = [compare(WORK / z, "y", year=True)]
    else:
        result = [compare(WORK / y, "y"), compare(WORK / z, "z")]
    output.write_text(json.dumps(result, indent=2) + "\n", newline="\n")
