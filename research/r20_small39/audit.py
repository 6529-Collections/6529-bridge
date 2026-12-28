"""Audit closed V39 handovers against native headers and charged receipt inputs."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from finality.codec import h
from reader.codec import check, parse
from research.r20.day_one import totals
from research.r20.model import OBS
from research.r20_medium.__main__ import CLOSED
from research.r20_reuse import outbound
from tools.r19.native_relay import state
from tools.r19.shs_cost import hx, raw

from .build import STARTS, verify
from .replay import EXPECTED

HERE = Path(__file__).resolve().parent
NAMES = {"action-c": "charge", "turn-d": "turn"}
INDEX = HERE / "runs.json"
ROUTES = {
    "direct": (True, False),
    "full": (False, False),
    "split": (True, True),
    "both": (False, True),
}


def verified(file, expected):
    data = file.read_bytes()
    check(sha256(data).hexdigest() == expected, "file digest mismatch")
    return data


def receipts(log, folder):
    rows = log["receipts"]
    nonces = Counter()
    last = 0
    for record in rows:
        n = record["number"]
        check(n > last and record["dataFile"] == f"{n}.bin", "out of order")
        last = n
        data = verified(folder / f"{n}.bin", record["sha256"])
        sender = record["sender"]
        check(
            hx(keccak(data)) == record["calldata"]
            and record["size"] == len(data) <= 125000
            and record["nonzero"] == len(data) - data.count(0)
            and 21000 <= record["gas"] <= 16000000
            and record["nonce"] == nonces[sender]
            and record["accepted"] is (record["refused"] is None),
            "different input, sender, cost or outcome",
        )
        if not record["accepted"]:
            check(
                record["logsHash"] == hx(keccak(b"\xc0"))
                and record["returnHash"]
                == hx(keccak(keccak(record["refused"].encode())[:4])),
                "unexpected refusal",
            )
        nonces[sender] += 1
    check(
        len(nonces) == 3
        and not rows[-1]["accepted"]
        and rows[-2]["accepted"]
        and rows[-2]["calldata"] == rows[-1]["calldata"]
        and rows[-2]["sender"] != rows[-1]["sender"],
        "terminal repeat",
    )
    for accepted, field in [(True, "accepted"), (False, "rejected")]:
        check(
            log[field] == totals([r for r in rows if r["accepted"] == accepted]),
            "wrong gas or calldata",
        )
    successful = [r for r in rows if r["accepted"]]
    return {
        "calls": len(rows),
        "success": log["accepted"],
        "controls": log["rejected"],
        "peak": max(r["gas"] for r in successful),
        "largest": max(r["size"] for r in successful),
    }


def checked_header(native, slot):
    row = native[slot]
    fields = state(row["state"])
    root = keccak(raw(row["state"]))
    check(
        slot == row["slot"] == row["height"] == fields[2]
        and slot // 8 == row["epoch"] == fields[4]
        and hx(root) == row["stateRoot"]
        and row["root"] == hx(h("BlockRoot.v1", 1, root, raw(row["fieldsHash"]))),
        "wrong native header",
    )
    return fields


def observations(log, native, folder, name):
    sequence = [
        *range(264, 5737, 288),
        *([5776, 5800] if name == "action-c" else [5768, 6024, 6056]),
    ]
    frontiers = log["frontiers"]
    expected = []
    prior = published = 0
    for s, entry in zip(sequence, frontiers, strict=True):
        values = checked_header(native, s)
        root = native[s]["root"]
        for i in [s + 16, s + 23]:
            checked_header(native, i)
            check(
                native[i]["finalized"] == {"epoch": s // 8, "root": root},
                "different finalization",
            )
        target = native[s + 16]["root"]
        v, w, x, f = entry["tally"]
        check(
            entry["slot"] == s
            and entry["from"] == prior
            and entry["root"] == root
            and target == entry["target"]
            and entry["support"] == native[s + 23]["root"]
            and 0 < f + v <= w
            and f <= w
            and 0 < v <= x <= w
            and 6 * v > 2 * max(2 * x, w - f),
            "wrong native support",
        )
        if s in EXPECTED[name]:
            check((v, w) == EXPECTED[name][s], "post-change weight")
        if s % 288 == 264:
            check(
                entry["mode"] == "handover"
                and values[12] != bytes(32)
                and values[13] == s + 24
                and s + 23 < values[13],
                "handover cutoff",
            )
        else:
            check(
                entry["mode"] == ("advance" if prior == published else "catchUp"),
                "unexpected publication path",
            )
            word = (
                values[0],
                raw(root),
                raw(native[s]["stateRoot"]),
                s // 8,
                s,
                s,
                values[3],
                values[1],
                values[16],
                values[11],
                raw(target),
                39,
            )
            image = encode([OBS], [(word, s + 16, s + 23, values[11])])
            check((folder / f"{s}.abi").read_bytes() == image, "publication data")
            expected.append(
                {
                    "from": published,
                    "to": s,
                    "root": root,
                    "commitment": hx(keccak(image)),
                }
            )
            published = s
        check(entry["published"] == published, "unexpected publicly available height")
        prior = s
    check(expected == log["publications"], "different publications")


def audit_run(log, native, folder, name, route, spec):
    reuse, split = ROUTES[route]
    check(
        log["profile"] == name
        and log["bootstrap"] == hx(STARTS[name])
        and log["version"] == 39
        and log["reuse"] is reuse
        and log["stops"] == ([4, 8] if split else [8])
        and log["runtime"]
        == {k: "0x" + v["runtime"] for k, v in spec["sizes"].items()},
        "wrong runtime or route",
    )
    stats = receipts(log, folder)
    observations(log, native, folder, name)
    rows = log["receipts"]
    positives = [r for r in rows if r["accepted"]]
    prepares = [
        i for i, r in enumerate(positives) if r["action"] == "R20Medium.prepare"
    ]
    check(
        len(prepares) == len(log["frontiers"]) * int(split)
        and all(
            i + 1 < len(positives)
            and positives[i + 1]["action"]
            in {"R20Medium.handover", "R20Medium.catchUp", "R20Medium.advance"}
            and positives[i]["sender"] != positives[i + 1]["sender"]
            for i in prepares
        ),
        "wrong relay split",
    )
    replaced = name == "turn-d"
    check(
        sum(r["refused"] == "NeedNewList()" for r in rows) == int(replaced)
        and sum(r["action"] == "R20Medium.register" for r in positives)
        == 1 + int(replaced)
        and sum(r["action"] == "R20Medium.reuse" for r in positives) == int(reuse),
        "wrong identity handling",
    )
    for i, t in enumerate(log["transitions"]):
        changed = replaced and i == 19
        method = (
            "replace"
            if changed
            else "reuse"
            if reuse and i == 19 + int(replaced)
            else "install"
        )
        check(
            t["slot"] == i * 288 + 264
            and t["day"] == 20747 + i
            and t["count"] == 6 - int(replaced and i >= 19)
            and t["mode"] == method,
            "different table route",
        )
    check(len(log["transitions"]) == 20 + int(replaced), "missing table")
    return dict(
        stats,
        prepares=len(prepares),
        publications=log["posts"],
        lastTables=[t["table"] for t in log["transitions"][19:]],
    )


def canonical(log):
    # Anvil may move its block clock by a second while deploying a local stack.
    for r in log["receipts"]:
        del r["block"], r["timestamp"]
    return log


def native_states(directory, name):
    sealed = outbound.CLOSED if name == "action-c" else CLOSED
    manifest = parse(verified(directory / "CLOSED.json", sealed))
    filename = "history/states.json"
    native = json.loads(verified(directory / filename, manifest["sha256"][filename]))
    return sealed, native


def summary(archive, output):
    pins = parse(INDEX.read_bytes())
    result = {}
    for name in NAMES:
        sealed, native = native_states(archive / name, name)
        spec = verify(output / ("build-" + name), name)
        stats = {}
        histories = []
        check(set(pins[name]) == set(ROUTES) | {"repeat"}, "incomplete comparison")
        for role, entry in pins[name].items():
            folder = output / entry["directory"]
            log = parse(verified(folder / "run.json", entry["sha256"]))
            stats[role] = audit_run(
                log, native, folder, name, "direct" if role == "repeat" else role, spec
            )
            histories.append(log)
        reference = histories[0]
        check(
            all(
                log["frontiers"] == reference["frontiers"]
                and log["publications"] == reference["publications"]
                for log in histories
            ),
            "different authenticated outcomes",
        )

        def get(k, mapping=pins[name]):
            e = mapping[k]
            return canonical(
                parse(verified(output / e["directory"] / "run.json", e["sha256"]))
            )

        check(get("direct") == get("repeat"), "ordinary direct replay changed")
        result[name] = {
            "sealed": sealed,
            "publications": reference["publications"],
            "cases": stats,
        }
    return result


if __name__ == "__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("archive", type=Path)
    cmd.add_argument("output", type=Path)
    args = cmd.parse_args()
    print(json.dumps(summary(args.archive, args.output), indent=2, sort_keys=True))
