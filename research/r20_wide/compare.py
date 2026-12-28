"""Verify paired receipt histories, verdicts and costs across two storage layouts."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check

from .build import HERE


def hash_json(obj):
    return sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def costs(rows):
    def summarize(x):
        return {
            "count": len(x),
            "gas": sum(r["gas"] for r in x),
            "size": sum(r["size"] for r in x),
            "peak": max(r["gas"] for r in x),
            "largest": max(r["size"] for r in x),
        }

    success = [r for r in rows if r["accepted"]]
    failed = [r for r in rows if not r["accepted"]]
    result = {"success": summarize(success), "refused": summarize(failed)}
    for action in ("constructor", "stage", "install", "advance", "reuse"):
        records = [r for r in success if r["action"].endswith("." + action)]
        if records:
            result[action] = summarize(records)
    check(
        (result["constructor"]["count"], result["advance"]["count"]) == (11, 23),
        "shape",
    )
    result["firstInstall"] = next(
        r["gas"] for r in success if r["action"].endswith(".install")
    )
    result["finalSix"] = [r["gas"] for r in success[-6:]]
    return result


def common(row):
    return {
        k: v for k, v in row.items() if k not in ("gas", "tx", "block", "timestamp")
    }


def data(path):
    return json.loads(path.read_bytes())


def signature(report, n):
    h = report["history"]
    windows = report["eligibility"]
    for row, window in zip(h, windows, strict=True):
        check(
            row["slot"] == window["slot"] and row["tally"][0] == window["stake"],
            "support disagreement",
        )
        check(
            int(window["current"], 16).bit_count() == 7 * n // 8,
            "different signer count",
        )
        for k in ("current", "prior", "eligible"):
            check(0 <= int(window[k], 16) < 1 << n, "mask width")
    check(any(int(x["current"], 16) >> (n - 1) for x in windows), "highest bit unused")
    return {
        "history": hash_json(h),
        "tally": hash_json([r["tally"] for r in h]),
        "digest": hash_json([r["digest"] for r in h]),
        "eligibility": hash_json(windows),
        "lastFour": [
            {
                "slot": r["slot"],
                "tally": r["tally"],
                "participants": int(x["current"], 16).bit_count(),
                "eligible": int(x["eligible"], 16).bit_count(),
                "weight": x["weight"],
                "primary": x["primary"],
                "accountOrder": x["accountOrder"],
            }
            for r, x in zip(h[-4:], windows[-4:], strict=True)
        ],
    }


def check_transcript(path, report, spec):
    digests = {k: "0x" + v["runtime"] for k, v in spec["build"]["sizes"].items()}
    check(report["runtime"] == digests, "unexpected deployed code")
    for row in report["receipts"]:
        check(row["dataFile"] == str(row["number"]) + ".bin", "file number")
        blob = (path / row["dataFile"]).read_bytes()
        check(
            row["calldata"] == "0x" + keccak(blob).hex()
            and row["sha256"] == sha256(blob).hexdigest(),
            "call data",
        )
        check(
            0 < row["gas"] <= 16_000_000 and len(blob) == row["size"] <= 125_000,
            "receipt cap",
        )
        check(row["accepted"] == (row["refused"] is None), "verdict")
        if row["contract"]:
            check(
                row["returnHash"] == digests[row["action"].split(".")[0]],
                "created runtime",
            )
    summary = costs(report["receipts"])
    control = spec["cases"][report["profile"]]
    for k, name in (("accepted", "success"), ("rejected", "refused")):
        check(
            (control[k]["gas"], control[k]["bytes"], control[k]["count"])
            == (summary[name]["gas"], summary[name]["size"], summary[name]["count"]),
            "different gas or payload",
        )
    return summary


def compare(storage, packed):
    specs = [data(x / "summary.json") for x in (storage, packed)]
    n = specs[0]["build"]["seats"]
    for label, s in zip(("storage", "packed"), specs, strict=True):
        digest = sha256((json.dumps(s["build"], indent=2) + "\n").encode()).hexdigest()
        check(digest == data(HERE / "compiled.json")[f"{n}-{label}"], "build mismatch")
    check(
        specs[0]["plans"] == specs[1]["plans"]
        and specs[0]["cases"].keys() == specs[1]["cases"].keys(),
        "different setup",
    )
    result = {"seats": n, "windows": {}, "charges": {}}
    for name in specs[0]["cases"]:
        a, b = [data(x / name / "run.json") for x in (storage, packed)]
        for key in ("history", "eligibility", "version", "profile"):
            check(a[key] == b[key], "different " + key)
        check(a["version"] == 28 and a["profile"] == name, "wrong run")
        for x, y in zip(a["receipts"][11:], b["receipts"][11:], strict=True):
            check(
                common(x) == common(y),
                "different call or result at " + str(x["number"]),
            )
        offset = name.split("-")[-1]
        identities = signature(b, n)
        expected = data(HERE / "predicted.json")[str(n)][offset]
        check(
            all(identities[k] == expected[k] for k in ("history", "digest", "tally")),
            "different independently predicted history",
        )
        check(
            result["windows"].setdefault(offset, identities) == identities,
            "different schedule",
        )
        result["charges"][name] = {
            "storage": check_transcript(storage / name, a, specs[0]),
            "packed": check_transcript(packed / name, b, specs[1]),
        }
    check(
        set(specs[0]["cases"])
        == {
            route + "-" + offset
            for route in ("full", "reuse")
            for offset in result["windows"]
        },
        "both modes required",
    )
    return result


def meter(source, location):
    """Cross-check the EELS summary against its exact source transcript."""
    content = (source / "run.json").read_bytes()
    report = json.loads(content)
    logged = data(location / "result.json")
    check(
        logged["source"] == sha256(content).hexdigest()
        and logged["program"] == "16898000911c1e3caa57be08509536c10ae92d3e",
        "wrong execution",
    )
    bills = logged["calls"]
    for x, y in zip(report["receipts"], bills, strict=True):
        check(
            (
                x["action"],
                x["sender"],
                x["to"] or x["contract"],
                x["calldata"],
                x["nonce"],
                x["timestamp"],
                x["size"],
                x["logsHash"],
                x["returnHash"],
                x["refused"],
            )
            == (
                y["name"],
                y["origin"],
                y["to"],
                y["inputKeccak"],
                y["nonce"],
                y["timestamp"],
                y["inputBytes"],
                y["logsKeccak"],
                y["returnHash"],
                y["refused"],
            ),
            "different call",
        )
        check(
            y["gasLimit"] == 16_000_000
            and y["preRefund"] <= 16_000_000
            and y["gasUsed"] <= 16_000_000
            and not y["mockValueWei"],
            "meter bounds",
        )
        check(
            y["stateGas"]
            == 1530 * (y["runtimeBytes"] + 120 * y["newAccounts"] + 64 * y["newSlots"]),
            "state accounting",
        )
    ok = [r for r in bills if not r["refused"]]
    return dict(
        costs(
            [
                {
                    "accepted": not r["refused"],
                    "action": r["name"],
                    "size": r["inputBytes"],
                    "gas": r["gasUsed"],
                }
                for r in bills
            ]
        ),
        state=sum(r["stateGas"] for r in ok),
        firstInstallSlots=next(
            r["newSlots"] for r in ok if r["name"].endswith(".install")
        ),
        slots=sum(r["newSlots"] for r in ok),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("storage", type=Path)
    cli.add_argument("packed", type=Path)
    cli.add_argument("--amsterdam", type=Path, help="Meter result for packed reuse-16")
    args = cli.parse_args()
    result = compare(args.storage, args.packed)
    if args.amsterdam:
        result["amsterdam"] = meter(args.packed / "reuse-16", args.amsterdam)
    print(json.dumps(result, indent=2))
