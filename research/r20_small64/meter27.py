"""Replay exact local calls on the pinned offline Amsterdam interpreter."""

import json
import shutil
import sys
from hashlib import sha256

from .build import FINAL as BASE
from .build import WORK as ROOT

FORK = BASE / "fork-model"


def digest(data):
    return sha256(data).hexdigest()


def read(path, pin):
    data = path.read_bytes()
    if digest(data) != pin:
        raise ValueError("wrong pin " + str(path))
    return data


read(
    FORK / "common.py",
    "1e940f8e87302dbd41cf68b274f679caf096c434643447bd568d5ecbf1e1e803",
)
read(
    FORK / "meter.py",
    "9db325c4eb0ab2249b6ea53f6b9867166d1c71ce964a1ad5e3d7e140a4cd7812",
)
sys.path.insert(0, str(FORK))
from common import REV, ams, hx, keccak, require
from meter import Meter

require(REV == "16898000911c1e3caa57be08509536c10ae92d3e", "execution spec")
LIMIT = 16_000_000


def raw(s):
    return bytes.fromhex(s.removeprefix("0x"))


def replay(source, pin, target):
    require(
        target.resolve().parent == ROOT and source.resolve().parent == ROOT,
        "private data",
    )
    report = json.loads(read(source / "run.json", pin))
    require(report["version"] == 27, "split deployment only")
    target.mkdir()
    m = Meter(ams)
    for a in sorted({row["sender"] for row in report["receipts"]}):
        m.actor(raw(a))
    for row in report["receipts"]:
        n = row["number"]
        require(
            row["dataFile"] == f"{n}.bin"
            and 1 <= n - m.counter <= 2
            and row["size"] <= 125000,
            "sequence",
        )
        # Membership tests explicitly mine a timestamp-only block before changing the clock.
        if n == m.counter + 2:
            require(row["action"] == "R20Medium.advance", "unexpected empty block")
            m.counter += 1
        require(shutil.disk_usage(ROOT).free > 19.75 * (1 << 30), "reserve")
        data = read(source / row["dataFile"], row["sha256"])
        require(hx(keccak(data)) == row["calldata"], "calldata")
        dest = raw(row["to"]) if row["to"] else None
        result = m.run(
            row["action"],
            raw(row["sender"]),
            data,
            to=dest,
            gas_limit=LIMIT,
            timestamp=row["timestamp"],
            revert=row["refused"],
        )
        b = result.bill
        require(
            b["gasLimit"] == LIMIT
            and b["preRefund"] <= LIMIT
            and b["gasUsed"] <= LIMIT
            and b["nonce"] == row["nonce"]
            and b["to"] == (row["to"] or row["contract"])
            and b["inputKeccak"] == row["calldata"]
            and not b["mockValueWei"],
            "tx context",
        )
        require(
            b["returnHash"] == row["returnHash"] and b["logsKeccak"] == row["logsHash"],
            "observable results",
        )
        if row["contract"]:
            require(
                b["returnHash"] == report["runtime"][row["action"].split(".")[0]],
                "deployed code",
            )
        if row["refused"]:
            require(not b["slotWrites"] and not b["contracts"], "failed state writes")
        (target / f"{n}.json").write_text(json.dumps(b, sort_keys=True), newline="\n")
    summary = {"program": REV, "source": pin, "calls": m.bills}
    data = (json.dumps(summary, sort_keys=True) + "\n").encode()
    (target / "result.json").write_bytes(data)
    print("complete", len(m.bills), digest(data))


if __name__ == "__main__":
    replay(ROOT / sys.argv[1], sys.argv[2], ROOT / sys.argv[3])
