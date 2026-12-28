"""Rebuild unsigned batches from six validators and reconcile a relay journal offline."""

import argparse
import json
import time
from pathlib import Path

from .sepolia import ROOT, calldata, frame, raw, roster
from .stream import ANCHOR, SCHEDULE, WALLET, follow

BUILD = ROOT / "work/recovery-out"
# Stop to publish the first score, catch up to a recent checkpoint after
# the interruption, then publish one further score as new blocks arrive.
PUBLISH = (444, 468, 478)
MAX_AGE = 180


def agreement(directory, row, timeout):
    slot = row["slot"]
    deadline = time.monotonic() + timeout
    nodes = []
    for i in range(6):
        path = directory / f"node-{i}-{slot}.json"
        while not path.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Missing validator {i} at slot {slot}")
            time.sleep(.1)
        node = json.loads(path.read_bytes())
        if node["node"] != i or any(node[k] != row[k] for k in ("slot", "height", "root", "finalizedRoot")):
            raise ValueError(f"Validator {i} disagrees at slot {slot}")
        nodes.append(node)
    seats = sum(len(v["keyIndices"]) for v in row["votes"])
    if (len({n["pid"] for n in nodes}) != 6 or len({n["keyId"] for n in nodes}) != 6
            or sum(n["proposal"] for n in nodes) != 1
            or sum(n["vote"] for n in nodes) != seats):
        raise ValueError(f"Unexpected validator duties at slot {slot}")
    proposer = next(n for n in nodes if n["proposal"])
    if raw(proposer["keyId"]) != raw(row["header"])[88:120]:
        raise ValueError(f"Unexpected proposer at slot {slot}")
    if any(n["voteSlot"] != (slot - 1 if n["vote"] else None) for n in nodes):
        raise ValueError(f"Unexpected vote slot at slot {slot}")
    return nodes


def batches(directory, address, start, timeout=180):
    if len(raw(address)) != 20 or not any(raw(address)) or start <= 0:
        raise ValueError("Expected a feed address and the wall time of slot 432 in seconds")
    feed = json.loads((BUILD / "SepoliaStream.sol/SepoliaStream.json").read_bytes())
    app = json.loads((BUILD / "FreshNic.sol/FreshNic.json").read_bytes())

    def call(label, target, data, **extra):
        return dict(label=label, target=target, data=data, **extra)

    yield call("deploy-replay", None, calldata(feed, "constructor"))
    yield call("deploy-demo", None, calldata(app, "constructor", address, start))
    parent = ANCHOR
    batch = []
    proofs = {}
    for slot in range(432, PUBLISH[-1] + 1):
        row = follow(directory, slot, timeout)
        agreement(directory, row, timeout)
        if raw(row["header"])[56:88] != raw(parent):
            raise ValueError(f"Broken parent link at slot {slot}")
        parent = row["root"]
        if slot == 433:
            header = json.loads((directory / "header.json").read_bytes())
            if (header["anchorRoot"] != ANCHOR or header["rules"]["scheduleRoot"] != SCHEDULE
                    or header["wallet"].lower() != WALLET):
                raise ValueError("Unexpected source profile")
        if slot % 24 == 0:
            day = row["roster"]
            yield call(f"roster-{day['day']}", "replay", calldata(feed, "openRoster", day["day"], roster(day)))
        if row["proofs"]:
            proofs[row["root"]] = row
        batch.append(frame(row))
        if len(batch) == 6 or slot % 24 == 23 or slot in PUBLISH:
            begin = slot - len(batch) + 1
            yield call(f"relay-{begin}-{slot}", "replay", calldata(feed, "relayBatch", batch),
                       slot=slot, root=parent, finalizedRoot=row["finalizedRoot"])
            batch = []
        if slot in PUBLISH:
            snapshot = proofs[row["finalizedRoot"]]
            p = snapshot["proofs"]
            data = calldata(app, "observe", raw(snapshot["root"]), snapshot["height"],
                            tuple(raw(p[k]) for k in ("binding", "principal", "nic")))
            yield call(f"observe-{snapshot['height']}", "demo", data, root=snapshot["root"],
                       height=snapshot["height"], nic=snapshot["nic"], slot=slot,
                       scheduledAt=start + (snapshot["slot"] - 432) * 8)


def timely(calls, confirmed_at, skipped):
    """Omit expired observations, never the blocks needed to verify later scores.

    confirmed_at(batch) must return the timestamp of the canonical block
    containing that successful batch. Using the same receipt on restart
    keeps the prefix stable. FreshNic enforces age again at execution.
    """
    previous = None
    for call in calls:
        if call["target"] == "demo":
            if (previous is None or previous["target"] != "replay"
                    or previous.get("finalizedRoot") != call["root"] or previous.get("slot") != call["slot"]):
                raise ValueError("Observation does not follow its checkpoint")
            timestamp = confirmed_at(previous)
            if type(timestamp) is not int or timestamp < call["scheduledAt"]:
                raise ValueError("Missing receipt time or future checkpoint")
            if timestamp - call["scheduledAt"] > MAX_AGE:
                skipped(call, timestamp)
                previous = None
                continue
        previous = call
        yield call


def reconcile(calls, journal, lookup, canonical):
    """Return the unsubmitted suffix only after checking the durable prefix.

    lookup(hash) supplies decoded transaction and receipt facts. A missing
    receipt is pending. Never treat it as an instruction to send again.
    """
    iterator = iter(calls)
    seen = set()
    for i, saved in enumerate(journal):
        if saved["hash"] in seen or saved["nonce"] != journal[0]["nonce"] + i:
            raise ValueError(f"Discontinuous journal at index {i}")
        seen.add(saved["hash"])
        expected = next(iterator, None)
        if expected is None or expected != saved["call"]:
            raise ValueError(f"Changed source input at index {i}")
        record = lookup(saved["hash"])
        if record is None:
            raise TimeoutError(f"Receipt pending at index {i}")
        if (record["hash"] != saved["hash"] or record["nonce"] != saved["nonce"]
                or record["status"] != 1 or record["input"] != expected["data"]
                or record["blockHash"] != canonical(record["block"])
                or record["blockHash"] != saved.get("blockHash", record["blockHash"])):
            raise ValueError(f"Unconfirmed relay prefix at index {i}")
    return iterator


def supervise(worker, before_restart, retries=3):
    """Restart a temporary failure (exit 75) only. The worker reconciles before resuming."""
    for attempt in range(retries + 1):
        code = worker()
        if code == 0:
            return attempt
        if code != 75 or attempt == retries:
            raise RuntimeError(f"Relay stopped with status {code} after {attempt} restarts")
        before_restart(attempt + 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("feed")
    parser.add_argument("start", type=int)
    parser.add_argument("--observed-timing", action="store_true",
                        help="Apply the three batch inclusion times measured in this Sepolia trial")
    args = parser.parse_args()
    calls = batches(args.directory, args.feed, args.start)
    if args.observed_timing:
        offsets = {444: 132, 468: 408, 478: 456}
        calls = timely(calls, lambda batch: args.start + offsets[batch["slot"]], lambda *_: None)
    for item in calls:
        print(json.dumps(item), flush=True)
