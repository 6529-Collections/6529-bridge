"""Checks for a single sealed V29 run and its constructor context."""

import json
from hashlib import sha256

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_large_meter.evidence import ANCHOR, SCHEMA, read
from tools.r19.daily_cost import hx

RUN = "53acf16f8770c4e6223d048b181039779c9031be3d810d597501ab423d2e0329"
CONTROLLER = "0x0dcd1bf9a1b36ce34237eeafef220932846bcd82"
DAY = 20767
PREPARE = 139


def archive(folder):
    data = (folder / "run.json").read_bytes()
    check(sha256(data).hexdigest() == RUN, "run pin")
    return json.loads(data)


def payload(folder, row):
    name = f"{row['number']}.bin"
    check(row["dataFile"] == name, "archive member")
    data = (folder / name).read_bytes()
    check(
        len(data) == row["size"]
        and sha256(data).hexdigest() == row["sha256"]
        and hx(keccak(data)) == row["calldata"],
        "calldata pin",
    )
    return data


def policy(folder, run):
    constructor = payload(folder, run["receipts"][13])
    boot, initial, *helpers = read(SCHEMA, constructor[-63 * 32 :])
    check(
        hx(boot) == ANCHOR["split"]
        and boot == keccak(encode([SCHEMA[1]], [initial]))
        and helpers == [row["contract"] for row in run["receipts"][:3]],
        "initialization",
    )
    prior, chosen = run["history"][-2:]
    check([prior["slot"], chosen["slot"]] == [6024, 6064], "selection")
    return {
        "chainId": 31337,
        "verifierVersion": 29,
        "controller": {
            "address": CONTROLLER,
            "runtimeHash": run["runtime"]["R20Medium"],
        },
        "bootstrap": hx(boot),
        "network": hx(initial[-1][0]),
        "scheduleRoot": hx(initial[4][19]),
        "acceptedRoot": prior["root"],
        "selectedRoot": chosen["root"],
    }
