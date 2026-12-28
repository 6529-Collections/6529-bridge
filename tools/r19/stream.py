"""Follow two local validator processes and prepare unsigned Sepolia inputs offline."""

import argparse
import json
import time
from pathlib import Path

from .sepolia import ROOT, calldata, frame, raw, roster

BUILD = ROOT / "work/stream-out/SepoliaStream.sol"
ANCHOR = "0xd7f2939e04a075e051c17910282477b6536308677ba09c825c9a48bd4388dd6d"
SCHEDULE = "0xd80d275e45245feee8f7241ed23fcc789f1d1a8c9e2bffb54df50e2357627436"
WALLET = "0x5c1300ed5c1b87e373c74c59140477bd23663251"


def follow(directory, slot, timeout):
    path = directory / f"checked-{slot}.json"
    deadline = time.monotonic() + timeout
    while not path.is_file():
        if time.monotonic() >= deadline:
            raise TimeoutError(f"No second validation at slot {slot}")
        time.sleep(.1)
    row = json.loads((directory / f"{slot}.json").read_bytes())
    attestation = json.loads(path.read_bytes())
    expected = dict(slot=slot, height=slot - 424, root=row["root"], finalizedRoot=row["finalizedRoot"])
    if attestation != expected or row["slot"] != slot or row["height"] != slot - 424:
        raise ValueError(f"Validator disagreement at slot {slot}")
    return row


def calls(directory, replay_address, last, timeout=180):
    if len(raw(replay_address)) != 20 or not any(raw(replay_address)) or last < 444:
        raise ValueError("Expected a nonzero feed address and at least one usable checkpoint")
    feed = json.loads((BUILD / "SepoliaStream.json").read_bytes())
    demo = json.loads((BUILD / "SepoliaNic.json").read_bytes())

    def call(label, target, data, **extra):
        return dict(label=label, target=target, data=data, **extra)

    yield call("deploy-replay", None, calldata(feed, "constructor"))
    yield call("deploy-demo", None, calldata(demo, "constructor", replay_address))
    batch = []
    pending = {}
    parent = ANCHOR
    last_nic = None
    for slot in range(432, last + 1):
        b = follow(directory, slot, timeout)
        if raw(b["header"])[56:88] != raw(parent):
            raise ValueError(f"Broken parent link at slot {slot}")
        parent = b["root"]
        if slot == 433:
            header = json.loads((directory / "header.json").read_bytes())
            if (header["anchorRoot"] != ANCHOR or header["rules"]["scheduleRoot"] != SCHEDULE
                    or header["wallet"].lower() != WALLET):
                raise ValueError("Unexpected source profile")
        if slot % 24 == 0:
            day = b["roster"]
            yield call(f"roster-{day['day']}", "replay", calldata(feed, "openRoster", day["day"], roster(day)))
        if b["proofs"]:
            pending[b["root"]] = b
        accepted = pending.pop(b["finalizedRoot"], None)
        batch.append(frame(b))
        changed = accepted is not None and accepted["nic"] != last_nic
        if len(batch) == 6 or slot % 24 == 23 or slot == last or changed:
            start = slot - len(batch) + 1
            yield call(f"relay-{start}-{slot}", "replay", calldata(feed, "relayBatch", batch),
                       slot=slot, root=b["root"], finalizedRoot=b["finalizedRoot"])
            batch = []
        if changed:
            p = accepted["proofs"]
            proofs = tuple(raw(p[key]) for key in ("binding", "principal", "nic"))
            height = accepted["height"]
            data = calldata(demo, "observe", raw(accepted["root"]), height, proofs)
            yield call(f"observe-{height}", "demo", data, root=accepted["root"], height=height,
                       nic=accepted["nic"], slot=slot)
            last_nic = accepted["nic"]
    if last_nic is None:
        raise ValueError("No finalized NIC proof")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("replay_address")
    parser.add_argument("--last", type=int, required=True)
    args = parser.parse_args()
    for item in calls(args.directory, args.replay_address, args.last):
        print(json.dumps(item), flush=True)
