"""Subset of Block v1 used by the stock-clock experiment, with no TXS section."""

from struct import unpack_from

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.compact import tag, word

HEADER = bytes.fromhex("4103000141010001")
BODY = bytes.fromhex("41020001")
CONTEXT = bytes.fromhex("00010000000100000080")
EMPTY = tag("BodySection", word(0), word(0))
FIELDS = keccak(b"6529.BlockHeaderFields.v1")
ROOT = keccak(b"6529.BlockRoot.v1") + word(1)
LEAF = keccak(b"6529.TxHistoryLeaf.v2")


def context(block, height):
    """Check CE framing before taking the sole 128-byte section-1 item."""
    check(568 <= len(block) <= 65536 and block[:8] == HEADER, "block header")
    rule, slot, h = unpack_from(">IQQ", block, 40)
    check(
        h == height and slot >= height and rule == min(18, 1 + slot // 2880),
        "height or rule",
    )
    body_size, version, count = unpack_from(">IHI", block, 316)
    offset = 422 + 25 * count
    check(
        count <= 8
        and version == 1
        and body_size == len(block) - offset
        and body_size >= 146
        and block[offset : offset + 4] == BODY,
        "block body framing",
    )
    (sections,) = unpack_from(">I", block, offset + 4)
    check(
        1 <= sections <= 6 and block[offset + 8 : offset + 18] == CONTEXT,
        "context framing",
    )
    c = block[offset + 18 : offset + 146]
    expected = (
        slot,
        20746 * 86400000 + slot * 30000,
        slot // 8,
        20746 + slot // 2880,
        rule,
    )
    check(
        unpack_from(">QQQII", c) == expected and c[32:96] == block[60:124],
        "context mismatch",
    )
    # A transaction leaf requires the native txId and signature-list hash.
    # Never represent a present TXS section as an empty list.
    pos, previous = offset + 146, 1
    for _ in range(sections - 1):
        check(pos + 6 <= len(block), "missing section")
        section, n = unpack_from(">HI", block, pos)
        check(section != 6, "unsupported TXS")
        check(
            previous < section <= 5 and 1 <= n <= (len(block) - pos - 6) // 4,
            "section framing",
        )
        previous, pos = section, pos + 6
        for _ in range(n):
            check(pos + 4 <= len(block), "missing item")
            (length,) = unpack_from(">I", block, pos)
            pos += 4 + length
    check(pos == len(block), "body length")
    return c


def block_root(block):
    """Header fields and root as defined in chain-tx/src/block.rs."""
    rule, slot, height = unpack_from(">IQQ", block, 40)
    size, encoding, count = unpack_from(">IHI", block, 316)
    fields = keccak(
        FIELDS
        + block[8:40]
        + word(rule)
        + word(slot)
        + word(height)
        + block[60:124]
        + keccak(block[124:220])
        + block[252:316]
        + word(size)
        + word(encoding)
        + keccak(block[322 : 326 + 25 * count])
    )
    return keccak(ROOT + block[220:252] + fields)


def leaf(height, c):
    return keccak(
        LEAF + word(height) + bytes(24) + c[8:16] + keccak(c) + EMPTY + word(0)
    )
