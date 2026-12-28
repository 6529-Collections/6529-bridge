"""Describe one offline two-provider Sepolia header sample. All times are seconds.

A confirmed row records the common finalized-height poll assigned to a block
whose hash both providers subsequently matched. The hash recheck can retry.
Its completion time and the lower-height cross-check for unequal heads are
not recorded. We rely on the sampler for both. Several samples can share a
finalized checkpoint. These correlated observations establish no guarantee,
consensus proof, transaction receipt, spending authority or approved policy.
"""

import argparse
import json
import math
from pathlib import Path
import re
from statistics import median


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _number(n):
    return type(n) in (float, int) and 0 <= n < 2**53


def _integer(n):
    return type(n) is int and _number(n)


def _stats(values):
    """Ordinary median and nearest-rank p95. Round only after comparisons."""
    v = sorted(values)
    if not v:
        return None
    x = (v[0], median(v), v[math.ceil(len(v) * .95) - 1], v[-1])
    return dict(zip(("min", "median", "p95", "max"), (round(i, 3) for i in x)))


def _gaps(times):
    return _stats(b - a for a, b in zip(times, times[1:]))


def _header(block, at):
    n, t, h = block["n"], block["time"], block["hash"]
    _require(_integer(n) and _integer(t) and t <= at + 12 and
             isinstance(h, str) and re.fullmatch("0x[0-9a-f]{64}", h), "bad header")
    return n


def _pair(pair):
    _require(isinstance(pair, list) and len(pair) == 2, "expected two providers")
    return pair


def _polls(rows):
    known, common = {}, {}
    for row in rows:
        at = row["at"]
        for block in _pair(row["final"]):
            n = _header(block, at)
            _require(known.setdefault(n, block) == block, "conflicting finalized headers")
        common[at] = min(row["final"], key=lambda b: b["n"])
    times = [known[n]["time"] for n in sorted(known)]
    _require(times == sorted(set(times)) and len({h["hash"] for h in known.values()}) == len(known),
             "inconsistent finalized history")
    return common, known


def _inclusions(rows):
    blocks = {}
    for item in rows:
        n = _header(item["block"], item["seen"])
        heads = _pair(item["heads"])
        _require(all(map(_integer, heads)) and n == min(heads) and
                 item["seen"] - item["block"]["time"] <= 120, "inconsistent head sample")
        _require(n not in blocks, "duplicate head sample")
        blocks[n] = item
    return blocks


def report(directory):
    """Read a sampler directory. An absent completion file leaves a partial run."""
    try:
        return _report(Path(directory))
    except (KeyError, TypeError) as exc:
        raise ValueError("incomplete or malformed observation") from exc


def _report(root):
    meta = json.loads((root / "started.json").read_bytes())
    begin = meta["time"]
    providers = _pair(meta["providers"])
    _require(all(isinstance(p, str) and p for p in providers) and providers[0] != providers[1],
             "expected two distinct providers")
    _require(_number(begin) and all(_integer(meta[k]) and meta[k] > 0
             for k in ("interval", "sampleEvery", "duration")), "invalid sampling cadence")
    target = math.ceil(meta["duration"] / meta["sampleEvery"])
    end = root / "completed.json"
    done = None
    if end.exists():
        done = json.loads(end.read_bytes())
        _require(isinstance(done, dict) and isinstance(done["pending"], list), "bad completion summary")
    until = done["done"] if done is not None else 2**53 - 1
    _require(_number(until) and begin <= until, "bad completion time")

    def read(name, clock=None):
        path = root / (name + ".jsonl")
        rows = [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []
        if clock:
            times = [row[clock] for row in rows]
            _require(all(_number(t) and begin <= t <= until for t in times) and
                     times == sorted(set(times)), "bad time sequence in " + name)
        return rows

    included = _inclusions(read("included", "seen"))
    polls = read("poll", "at")
    common, known = _polls(polls)
    errors = [r["at"] for r in read("unavailable", "at")]
    confirmed, changed = read("confirmed"), read("changed")
    pending = dict(included)
    times, seen = list(common), [r["seen"] for r in included.values()]
    _require(len(included) <= target, "more samples than scheduled")
    _require(all(t >= begin + i * meta["sampleEvery"] for i, t in enumerate(seen)),
             "samples ahead of schedule")
    brackets, delayed = [], []

    def check_result(row, accepted):
        _require(_number(row["seen"]), "invalid sighting time")
        n = _header(row["block"], row["seen"])
        original = pending.pop(n, None)
        _require(original and all(original[k] == row[k] for k in ("block", "heads", "seen")),
                 "missing, duplicate or inconsistent sample")
        if accepted is None and all(k not in row for k in ("finalizedAt", "finalBlock", "age", "sinceSeen")):
            return
        at = row["finalizedAt"]
        _require(_number(at) and at in common and row["seen"] <= at and
                 common[at] == row["finalBlock"] and common[at]["n"] >= n, "missing or inconsistent poll")
        for key, start in (("age", row["block"]["time"]), ("sinceSeen", row["seen"])):
            _require(_number(row[key]) and row[key] == at - start, "inconsistent " + key)
        index = next(i for i, t in enumerate(times) if t >= row["seen"] and common[t]["n"] >= n)
        first = times[index]
        _require(at == first or any(first <= e < at for e in errors), "unexplained late poll")
        if accepted:
            _require(known.get(n, row["block"]) == row["block"] and
                     (n == common[at]["n"] or row["block"]["time"] < common[at]["time"]),
                     "confirmed block disagrees with finalized history")
            if index and common[times[index - 1]]["n"] < n:
                brackets.append(first - times[index - 1])
            if at > first:
                delayed.append(at - first)

    for row in confirmed:
        check_result(row, True)
    for row in changed:
        check_result(row, False)
    outstanding = len(pending)
    if done is not None:
        for row in done["pending"]:
            check_result(row, None)
        counts = dict(included=len(included), accepted=len(confirmed), changed=len(changed), errors=len(errors))
        _require(not pending and all(_integer(done[k]) and done[k] == v for k, v in counts.items()),
                 "incomplete observation log")

    ages = [r["age"] for r in confirmed]
    # Compare exact elapsed seconds with the inclusive age limit in the local reader.
    return {
        "finished": done is not None, "target": target, "unobserved": target - len(included),
        "included": len(included), "confirmed": len(confirmed), "changed": len(changed),
        "pending": outstanding, "unavailable_events": len(errors), "polls": len(polls),
        "unequal_final_heights": sum(r["final"][0]["n"] != r["final"][1]["n"] for r in polls),
        "distinct_confirming_heads": len({r["finalBlock"]["n"] for r in confirmed}),
        "distinct_confirming_polls": len({r["finalizedAt"] for r in confirmed}),
        "confirmation_poll_gap_s": _stats(brackets), "unbracketed": len(confirmed) - len(brackets),
        "delayed_assignments": len(delayed), "assignment_delay_s": _stats(delayed),
        "first_block": next(iter(included), None), "last_block": next(reversed(included), None),
        "sample_span_s": round(seen[-1] - seen[0], 3) if seen else None,
        "sample_gap_s": _gaps(seen), "nominal_poll_s": meta["interval"], "poll_gap_s": _gaps(times),
        "sighting_lag_s": _stats(r["seen"] - r["block"]["time"] for r in included.values()),
        "block_to_poll_s": _stats(ages), "sighting_to_poll_s": _stats(r["sinceSeen"] for r in confirmed),
        "assumed_age_at_inclusion_s": 164,
        "modeled_usable": [
            dict(window_s=w, use_s=m, count=sum(164 + age + m <= w for age in ages))
            for w in (180, 900, 1200, 1800) for m in (0, 60)
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(report(args.directory), allow_nan=False, indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
