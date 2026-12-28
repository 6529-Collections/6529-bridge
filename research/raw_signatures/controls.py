"""Input correspondence controls for the original direct verifier."""

from .fixture import WIDTH, check
from .local import SENDERS, calldata, hx, selector, tx


def check_controls(local, gate, n, row):
    check(
        len(row) == WIDTH and row[0] == 1 and int.from_bytes(row[1:9], "big") == 8,
        "first slot",
    )
    before = local.rpc("eth_blockNumber")
    refused = {}

    def replace(pos, change=1):
        return row[:pos] + bytes([row[pos] ^ change]) + row[pos + 1 :]

    def fail(label, error, slot, raw):
        encoded = calldata(n, slot, 0, raw)
        expected = hx(selector(error + "()"))
        for sender in SENDERS:
            local.call(tx(gate, encoded, sender), error=expected)
        refused[label] = error

    # Slots 8 and 12 use the same physical leaf on different four-slot spans.
    # Changing only the caller's slot fails the wire check. Changing the row
    # to agree with it still fails the independently recomputed duty message.
    fail("callerSlot", "BadRow", 9, row)
    fail("callerSlotSameLeaf", "BadRow", 12, row)
    fail("callerAndRowSameLeaf", "BadDuty", 12, replace(8, 4))
    fail("physicalLeaf", "WrongLeaf", 8, replace(128))
    fail("role", "BadRow", 8, replace(0))
    fail("identity", "BadRow", 8, replace(13))
    fail("message", "BadDuty", 8, replace(124))
    fail("publicKey", "InvalidSignature", 8, replace(45))
    fail("signature", "InvalidSignature", 8, replace(WIDTH - 1))
    fail("truncated", "BadGroup", 8, row[:-1])
    fail("extended", "BadGroup", 8, row + b"\x00")
    fail("empty", "BadGroup", 8, b"")
    check(before == local.rpc("eth_blockNumber"), "control changed the local chain")
    return refused
