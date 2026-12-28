"""Run against the six action-c exports. All changes are in memory."""

from copy import deepcopy
from pathlib import Path

from reader.codec import check, parse

from .verify import EXPECTED, RECORDED, verify


def controls(evidence, pin):
    summary = verify(evidence, pin)
    refused = 0
    zero = "0x" + "00" * 32
    receipt = next(
        i
        for i, t in enumerate(evidence["transactions"])
        if t["receipt"]["blockHash"] == pin["after"]["hash"]
    )
    log = next(
        i
        for i, e in enumerate(evidence["transactions"][receipt]["receipt"]["logs"])
        if e["topics"][0] == RECORDED
    )

    def reject(path, value, *, anchor=False):
        nonlocal refused
        data, p = deepcopy((evidence, pin))
        target = p if anchor else data
        for k in path[:-1]:
            target = target[k]
        check(target[path[-1]] != value, "unchanged test case")
        target[path[-1]] = value
        try:
            verify(data, p)
        except ValueError:
            refused += 1
            return
        raise ValueError(f"accepted inconsistent field {path}")

    for at in ("before", "after", "header", "expired"):
        reject((at, "stateRoot"), zero, anchor=True)
        reject((at, "hash"), zero, anchor=True)
    reject(("archive", "codeHash"), zero, anchor=True)
    reject(("event",), zero, anchor=True)
    reject(("receiver", "codeHash"), zero)
    reject(("archive", "storageProof", 0, "key"), zero)
    reject(("archive", "storageProof", 1, "value"), "0x0")
    reject(("receiver", "storageProof", 0, "value"), "0x0")
    reject(("before", "receiver", "storageProof", 0, "proof"), [])
    reject(("after", "receiver"), evidence["before"]["receiver"])
    reject(("observations", 0, "stored"), zero)
    reject(("transactions", receipt, "receipt", "logs", log, "data"), zero)
    reject(("transactions", receipt, "raw"), evidence["transactions"][-1]["raw"])
    reject(("transactions", -1, "receipt", "status"), "0x1")
    reject(("transactions", -1, "refused"), "WrongAction()")
    reject(("blocks", -1, "parentHash"), zero)
    reject(("blocks", -1, "headerRlp"), "0x80")
    reject(("blocks", -1, "receiptsRoot"), zero)
    return summary, refused


if __name__ == "__main__":
    import sys

    folder = Path(sys.argv[1])
    for mode in EXPECTED:
        args = [
            parse((folder / (mode + suffix)).read_bytes())
            for suffix in (".json", ".pin.json")
        ]
        summary, count = controls(*args)
        print(mode, summary["transactions"], "receipts,", count, "controls refused")
