"""Read the stable prefix published by an independent native evidence replay.

The Ethereum reference contract checks the signed evidence itself. Hashes here
detect partial writes and bind local diagnostics. They confer no authority.
"""

from hashlib import sha256
import json
from time import monotonic, sleep

from reader.codec import check
from .native_delivery import load, prepare_claims, published_bytes
from .sepolia import raw


def snapshot(directory, network, genesis, days):
    marker = directory / "stable.json"
    if not marker.is_file():
        return None
    info = load(marker)
    check(raw(info["network"]) == network and raw(info["genesis"]) == genesis and
          raw(info["daysSha256"]) == days, "different source configuration")
    check(info["head"] == info["finalizedRoot"] and info["height"] == info["finalizedHeight"] > 0,
          "source did not select a finalized prefix")
    data = published_bytes(directory / "records.jsonl")
    if sha256(data).digest() != raw(info["recordsSha256"]):
        # Publication replaces the records before the matching marker.
        return None
    records = [json.loads(line) for line in data.splitlines()]
    check(len(records) == info["observedRecords"] and records and
          records[-1]["root"] == info["head"] and records[-1]["height"] == info["height"] and
          records[-1]["epoch"] == info["finalizedEpoch"] and
          records[-1]["recordSha256"] == info["recordSha256"], "different final checkpoint")
    for prev, step in zip(records,records[1:]):
        check(prev["epoch"] < step["epoch"] and prev["height"] <= step["height"] and
              prev["seenAtHeight"] <= step["seenAtHeight"], "out of order native checkpoints")
    return info, records


def windows(directory, network, genesis, days, collect, *, terminal, timeout=180):
    """Wait for independently replayed, stable heights and hold back unconfirmed suffixes."""
    check(terminal > 0 and timeout > 0, "invalid feed settings")
    history = sha256()
    height = 0
    previous = []
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        value = snapshot(directory, network, genesis, days)
        if value is None:
            sleep(.4)
            continue
        info, records = value
        check(records[:len(previous)]==previous and info["height"] >= height, "changed native history")
        if info["height"] == height:
            sleep(.6)
            continue
        for i in range(height+1,info["height"]+1):
            row = load(directory / f"{i}.json")
            data = raw(row["raw"])
            check(row["height"] == i and raw(row["network"]) == network, "different native block")
            history.update(len(data).to_bytes(8, "big"))
            history.update(data)
        check(history.digest() == raw(info["historySha256"]) and row["root"]==info["head"],
              "different signed prefix")
        confirmed = [r for r in records if r["seenAtHeight"] <= info["height"]]
        new = [r for r in confirmed if r["seenAtHeight"] > height]
        claims = [item for r in new for item in collect(r)]
        calls = prepare_claims(claims, confirmed, network)
        yield info, confirmed, calls
        if info["finalizedEpoch"] >= terminal:
            return
        height, previous = info["height"], records
        deadline = monotonic() + timeout
    raise TimeoutError("no complete advancing native prefix")
