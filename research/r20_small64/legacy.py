"""Check the original first creation at the real local gas limit and stop there."""

import json
import sys

from .meter27 import LIMIT, ROOT, Meter, ams, hx, keccak, raw, read, require


def check_first(directory):
    before = json.loads((directory / "run.json").read_bytes())
    tx = before["receipts"][0]
    require(
        before["version"] == 26
        and tx["action"] == "R20Body.constructor"
        and not tx["nonce"]
        and not tx["to"],
        "wrong original deployment",
    )
    code = read(directory / tx["dataFile"], tx["sha256"])
    require(
        hx(keccak(code))
        == "0xc1951eabda666f9b0a14f9b5ac5a173acaca4ebe0dee978cffe64b4e06fafe02",
        "original init hash",
    )
    m = Meter(ams)
    m.actor(raw(tx["sender"]))
    try:
        m.run(
            tx["action"],
            raw(tx["sender"]),
            code,
            gas_limit=LIMIT,
            timestamp=tx["timestamp"],
        )
    except ValueError as error:
        require(
            "OutOfGas" in str(error)
            and m.counter == 0
            and m.pre.get_account_optional(raw(tx["contract"])) is None,
            str(error),
        )
        print("V26 refused first creation", LIMIT, error)
        return
    raise ValueError("unexpected V26 deployment")


if __name__ == "__main__":
    check_first(ROOT / sys.argv[1])
