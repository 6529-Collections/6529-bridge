"""Check V39 direct, including the 22 authoritative day roots and installation rows."""

import json
import sys
from unittest.mock import patch

from eth_hash.auto import keccak

from research.r20_frames_meter.evidence import publish
from research.r20_large_meter.evidence import hx, word
from research.r20_large_meter.meter import check, m, priority
from research.r20_pick_meter import audit as prior
from research.r20_pick_meter import meter as driver
from research.r20_pick_meter import unit36
from research.r20_pick_meter.evidence import storage as check_heads
from research.r20_pick_meter.source import checked
from research.r20_progress_meter.evidence import FIRST, arguments

from .meter import BASELINE, CASE, LABEL, MANIFEST, OUT, baseline, inputs, keys, reserve


def publication(doc, row, selected, logs):
    # Reuse the V36 native decoder. The observation version is the sole
    # difference in the expected public point on these direct histories.
    check(doc["version"] == 39 and selected[-1] == 36, "observation schema")
    publish(doc, row, (*selected[:-1], 39), logs)


def history(case, doc, frames, initial, bills=None):
    check(case.run == LABEL, "label")
    with patch.multiple(unit36, baseline=lambda label: baseline(), publish=publication):
        return unit36.history(case, doc, frames, initial, bills)


def storage(saved, doc, checkpoints, initial):
    check_heads(saved, doc, checkpoints, initial)
    _, _, frames, _, _ = inputs(LABEL)
    fixed = {}
    directory = None
    pairs = None
    day = FIRST
    for (row, data), bill in zip(frames, saved["calls"], strict=True):
        if not row["accepted"]:
            continue
        method = row["action"].split(".")[-1]
        if method == "register":
            pairs = keccak(arguments(method, data)[0])
            (address,) = bill["contracts"].keys()
            directory = word(int(address, 16))
            fixed["directory"] = hx(directory)
        if method not in ("install", "reuse"):
            continue
        old = FIRST + 19 if day >= FIRST + 20 else 0
        record = checkpoints[day-FIRST]
        root = record["roster"]
        args = arguments(method, data)
        check((method == "install") == (old == 0), "open type")
        if old == 0:
            check(args[:2] == (day, pairs), "full installation")
        _, w, x, f = record["tally"]
        packed = w | x << 64 | f << 128 | 1024 << 192 | old << 208
        fields = (root, hx(word(packed)), hx(pairs), hx(directory), hx(keccak(args[-1])))
        fixed[f"authority{day}"] = root
        fixed.update({f"day{day}.{j}": field for j,field in enumerate(fields)})
        day += 1
    check(day == FIRST + 22 and len(fixed) == 133, "all days")
    fixed["bootstrap"] = "0x" + CASE.bootstrap
    n = checkpoints[-1]["finish"]
    for key, observed in saved["state"].items():
        check(all(observed[k] == v for k,v in fixed.items()), "day book or directory")
        check(int(observed["acceptedVersion"], 16) == 39, "authorized version")
        if key != "before" and int(key) >= n:
            check(int(observed["publishedVersion"], 16) == 39, "published version")


def compare(pin):
    data = json.loads(checked(OUT, LABEL + ".audit.json", pin))
    result = json.loads(checked(OUT, LABEL + ".result.json", data["result"]))
    old, archive = baseline()
    check(data["program"] == old["program"] == m.REV
          and data["counts"] == old["counts"] and len(data["checks"]) == 22
          and old["publications"][0]["root"] == data["publications"][0]["root"]
          and old["publications"][0]["commitment"] != data["publications"][0]["commitment"],
          "matching profile")
    for current, previous in zip(result["calls"][14:], archive["calls"][14:], strict=True):
        check(all(current[k] == previous[k] for k in
                  ("origin", "nonce", "to", "inputKeccak", "name", "refused", "stateGas")),
              "changed post-creation request or state gas")
    sections = {}
    for k in ("deployment", "enrollment", "initial", "handovers", "afterSetup",
              "final", "success", "refusals", "duplicate"):
        a, b = old["costs"][k], data["costs"][k]
        sections[k] = {"old": a, "new": b}
    for k in ("install", "reuse", "handover"):
        sections[k] = {"old": old["methods"]["R20Medium."+k],
                       "new": data["methods"]["R20Medium."+k]}
    for k, item in sections.items():
        item["delta"] = {
            field:item["new"][field] - item["old"][field] for field in
            ("count", "bytes", "prague", "amsterdam", "amsterdamPeak", "stateGas",
             "execution", "refund", "floorUplift")
        }
        n = item["new"]
        print(k, n["count"], n["amsterdam"], item["delta"]["amsterdam"], n["amsterdamPeak"])
    check(sections["install"]["new"]["count"] == 20 and sections["reuse"]["new"]["count"] == 2,
          "full and reused lists")
    summary = dict(manifest=MANIFEST, model=m.REV, case=LABEL, v36=BASELINE, v39=pin,
                   pairedPostCreation=90, identicalLinks=22, days=22, rosterWords=110,
                   snapshots=len(result["state"]), v36Head=old["publications"][0],
                   v39Head=data["publications"][0], costs=sections)
    print(driver.save("comparison.json", summary))


def main(method, *args):
    priority()
    with patch.multiple(driver, reserve=reserve, OUT=OUT), patch.multiple(
        prior, inputs=inputs, keys=keys, history=history, storage=storage, OUT=OUT
    ):
        if method == "native":
            case, doc, frames, _, initial = inputs(LABEL)
            print(history(case, doc, frames, initial)[-1])
        elif method == "audit":
            prior.audit(LABEL, *args)
        elif method == "compare":
            compare(*args)
        else:
            raise ValueError("choose native, audit or compare")


if __name__ == "__main__":
    main(*sys.argv[1:])
