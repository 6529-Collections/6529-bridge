"""Load the sealed sample and compare original and replayed state paths."""

import json
from dataclasses import dataclass, replace
from types import SimpleNamespace

from eth_hash.auto import keccak

from identity.verify import member
from research.delay_inputs.__main__ import REVISION
from research.delay_windows.archive import check, digest, load, read, u64, unhex
from tools.r19.delayed import Builder
from tools.r19.state_fixture import verify_absent

PIN = "06cbe4f2d6bff2d9d86e498b742296575128d447e05681ede8b19b37d90861c5"
FINALITY = "0x0c1a"
META = "0x0001"
DAY = "0x0d030000510a"  # TdhDay[20746]


def fingerprint(data):
    return digest(json.dumps(data, sort_keys=True, separators=(",", ":")).encode())


@dataclass(frozen=True)
class PathValue:
    encoded: bytes
    record: bytes


def opened(row, key, encoded):
    """Check a stock native path independently against the sealed state words."""
    fields, state, data = unhex(row["fieldsHash"]), unhex(row["state"]), unhex(encoded)
    words = [state[i:i + 32] for i in range(0, 576, 32)]
    target = unhex(key)
    check(len(data) > 503 + len(target), "missing state path")
    if key != FINALITY and data[503 + len(target)] == 0:
        verify_absent(SimpleNamespace(fields=fields, words=words), target, data)
        return PathValue(data, b"")
    body = member(encoded, fields, words, target)
    if key == FINALITY:
        expected = bytes([row["bits"]])
        for name in ("prevJustified", "justified", "finalized"):
            expected += u64(row[name + "Epoch"]) + unhex(row[name + "Root"])
        expected += u64(row["prevTargetWeight"]) + u64(row["currTargetWeight"])
        # The stock row omits oldestEpoch. The two readers compare all 149 bytes.
        check(len(body) == 145 and body[:-8] == expected, "different native Finality fields")
    elif key == META:
        check(body == (20746).to_bytes(4, "big"), "unexpected TDH cycle")
    else:
        check(key == DAY and len(body) == 280 and body[:8] == u64(20746 * 86400), "unexpected TDH day")
    return PathValue(data, target[:2] + b"\0\1" + body)


def stock_paths(history, directory):
    paths = {}
    for file in directory.glob("*.json"):
        record = read(file)
        if FINALITY not in record.get("proofs", {}):
            continue
        h = record["height"]
        row = history.rows[h]
        check(all(row[k] == record[k] for k in ("root", "epoch", "slot")), "wrong stock opening")
        data = record["proofs"][FINALITY]
        check(paths.setdefault(h, data) == data, "inconsistent Finality openings")
    return paths


def replayed_paths(history, prefix, directory, stock):
    meta = read(directory / "reproduction.json")
    check(meta["validator"] == REVISION and meta["slotMs"] == 30000 and meta["pinSha256"] == history.seal["pin"]
          and meta["height"] == len(history.rows)
          and meta["sha256U64BeLengthAndBlock"] == history.seal["historySha256"], "different replay")
    original = read(prefix / "evidence" / "summary.json")
    replayed = read(directory / "summary.json")
    for summary in (original, replayed):
        summary.pop("elapsedMs")
    check(original == replayed, "different replay summary")
    for name in ("records.jsonl", "votes.jsonl", "record.bin"):
        check((prefix / "evidence" / name).read_bytes() == (directory / name).read_bytes(),
              "different replay " + name)
    required = {708, 722}  # E89 and its first justification
    for epoch, rec in history.records.items():
        check(digest((directory / "records" / f"{epoch}.bin").read_bytes()) == rec["recordSha256"],
              "different replayed record")
        required.update((rec["height"], rec["seenAtHeight"]))
    daily = (prefix / "archive" / "days" / "20746.bin").read_bytes()
    check(daily.startswith(b"6529-own-tdh-day\x01" + (20746).to_bytes(4, "big"))
          and keccak(daily[:-32]) == daily[-32:], "unexpected native day file")
    paths = {}
    for h, row in history.rows.items():
        item = read(directory / f"block-{h}.json")
        check(all(row[k] == item[k] for k in ("root", "slot", "epoch", "height"))
              and set(item["proofs"]) == {FINALITY, META, DAY}, "different replayed opening")
        finality = item["proofs"][FINALITY]
        if h in stock:
            check(stock[h] == finality, "stock and replayed paths differ")
        meta_path = opened(row, META, item["proofs"][META])
        day_path = opened(row, DAY, item["proofs"][DAY])
        check(bool(day_path.record) == bool(meta_path.record) == (h >= 240), "unexpected TDH transition")
        if day_path.record:
            check(day_path.record[4:] == daily[21:301], "applied TDH day differs from stock export")
        if h in required:
            paths[h] = {
                FINALITY: opened(row, FINALITY, stock.get(h, finality)), META: meta_path, DAY: day_path,
            }
    return paths, meta


def extension(base, directory, pin):
    later = load(directory)
    check(later.seal["pin"] == pin and len(later.rows) > len(base.rows), "wrong later seal")
    check(all(later.rows[h] == row for h, row in base.rows.items()), "different block prefix")
    check(all(later.records[e] == rec for e, rec in base.records.items()), "different earlier record")
    return later


def unrecorded(history):
    epochs = range(2, max(history.records) + 1)
    missing = sorted(set(epochs).difference(history.records))
    candidate = history.rows[708]
    rows = list(history.rows.values())
    justified = [row for row in rows if row["justifiedEpoch"] == 89]
    check(candidate["slot"] == 712 and [row["height"] for row in justified] == list(range(722, 730))
          and all(row["justifiedRoot"] == candidate["root"] and row["finalizedEpoch"] == 87
                  for row in justified)
          and all(row["finalizedEpoch"] != 89 and row["finalizedRoot"] != candidate["root"] for row in rows)
          and history.records[88]["seenAtSlot"] == 737 and history.records[90]["seenAtSlot"] == 744
          and [e for e in missing if e <= 108] == [89, 91, 104, 106], "unexpected native checkpoint sequence")
    return {
        "noDurableRecord": missing,
        "epoch89": {
            "root": candidate["root"], "height": 708, "slot": 712, "justifiedAtHeights": [722, 729],
            "finalizedAtJustification": 87, "nextFinalized": [88, 90],
        },
    }


def route_inventory(builder, records, *, original):
    """Classify unavailable direct proofs separately from earlier-fact coverage."""
    direct, skipped = {}, {}
    for e in records:
        try:
            selected, _, starts, _, _ = builder.plan(e)
        except ValueError as exc:
            skipped.setdefault(str(exc), []).append(e)
        else:
            direct[e] = (selected["height"], starts[-1]["height"])
    if original:
        check(skipped == {
            "unsupported realization": [88, 93, 95],
            "skipped selected start": [92, 94, 97, 99],
            "missing boundary": [108],
        }, "different delayed support coverage")
    else:
        check(set(skipped) <= {"unsupported realization", "skipped selected start", "no native endorsement"},
              "incomplete extended coverage")
    supports = [h for _, h in direct.values()]
    check(supports == sorted(supports), "use support order to select earliest usable point")
    return direct, skipped


def sample(prefix, openings, extra, *, extended=None, through=None):
    original = extended is None
    if original:
        history = load(prefix)
        check(history.seal["pin"] == PIN and through is None, "expected sealed 900-slot sample")
    else:
        history = extended
        check(through in history.records and through > 108, "choose a later observed checkpoint")
    stock = stock_paths(history, openings)
    paths, meta = replayed_paths(history, prefix, extra, stock)
    if not original:
        history = replace(history, records={e: rec for e, rec in history.records.items() if e <= through})
    direct, skipped = route_inventory(Builder(prefix / "evidence", openings), history.records, original=original)
    missing = [e for e, rec in history.records.items() if rec["height"] not in stock]
    unseen = [e for e, rec in history.records.items() if rec["seenAtHeight"] not in stock]
    check([e for e in missing if e <= 108] == [2, 3, 92, 94, 97, 99] and not unseen,
          "different original path coverage")
    coverage = {
        "basePin": PIN, "history": history.seal["historySha256"], "reader": meta["sourceSha256"],
        "durable": len(history.records), "stockFinalityPaths": len(stock),
        "stockMissingSelected": missing, "stockMissingObserver": unseen,
        "directPlanned": len(direct), "directSkipped": skipped, **unrecorded(history),
        "firstDay": {"day": 20746, "height": 240, "slot": history.rows[240]["slot"],
                     "recordSha256": digest(paths[240][DAY].record)},
    }
    if not original:
        coverage.update(through=through, sourcePin=history.seal["pin"])
    return history, paths, direct, coverage
