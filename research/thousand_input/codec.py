"""Canonical grouped vote bodies for the private Trial 05 projection."""

from reader.codec import check, num, u, uint
from research.seats_input.frame import body as sections


def width(seats):
    check(1 <= uint(seats, 32) <= 65536, "unsupported seat count")
    return (seats + 7) // 8


def mask(indices, seats=1000):
    width(seats)
    bits = 0
    previous = -1
    for index in indices:
        check(previous < uint(index, 16) < seats, "wrong index or order")
        bits |= 1 << index
        previous = index
    return bits


def dense(data, count, seats):
    check(len(data) == width(seats), "wrong bitmap length")
    bits = int.from_bytes(data, "little")
    check(bits >> seats == 0 and bits.bit_count() == count, "bitmap padding or count")
    return bits


def participation(value, seats=1000):
    """Read the CE length and bitmap after the 0c19 record header."""
    size = width(seats)
    check(
        len(value) == 4 + size and value[:4] == u(size, 4), "wrong participation length"
    )
    bits = int.from_bytes(value[4:], "little")
    check(bits >> seats == 0, "wrong participation padding")
    return bits


def item(vote, indices, seats=1000):
    check(type(vote) is bytes and len(vote) == 152, "expected ChainVote")
    size = width(seats)
    count = len(indices)
    check(0 < count <= min(65535, seats), "wrong vote count")
    bits = mask(indices, seats)
    if 2 * count < size:
        suffix = b"".join(u(i, 2) for i in indices)
    else:
        suffix = bits.to_bytes(size, "little")
    return b"SHV2" + vote + u(count, 2) + suffix


def parse_item(data, seats=1000):
    size = width(seats)
    check(
        type(data) is bytes and len(data) >= 158 and data[:4] == b"SHV2",
        "wrong vote item",
    )
    vote, count, tail = data[4:156], num(data[156:158]), data[158:]
    check(0 < count <= seats, "wrong vote count")
    if 2 * count < size:
        check(len(tail) == 2 * count, "wrong sparse length")
        indices = [num(tail[i : i + 2]) for i in range(0, len(tail), 2)]
        mask(indices, seats)
    else:
        bits = dense(tail, count, seats)
        indices = []
        while bits:
            bit = bits & -bits
            indices.append(bit.bit_length() - 1)
            bits ^= bit
    return vote, indices


def ordered(pairs):
    """Return sidecar order across all statements and reject repeated duty seats."""
    result = sorted(pairs, key=lambda pair: (pair[0][:8], pair[1]))
    previous = None
    for vote, index in result:
        assignment = (vote[:8], index)
        check(assignment != previous, "repeated voter in duty")
        previous = assignment
    return result


def body(context, pairs, seats=1000):
    """Return CE bytes and native body root. Pairs are (ChainVote bytes, index)."""
    width(seats)
    check(type(context) is bytes and len(context) == 128, "wrong context length")
    groups = {}
    for vote, index in ordered(pairs):
        groups.setdefault(vote, []).append(index)
    return sections(
        context, [item(vote, groups[vote], seats) for vote in sorted(groups)]
    )


def parse_body(data, seats=1000):
    """Return the original context and expanded sidecar order from canonical CE."""
    width(seats)
    check(
        type(data) is bytes
        and len(data) >= 146
        and data[:4] == bytes.fromhex("41020001")
        and data[8:18] == bytes.fromhex("00010000000100000080"),
        "wrong context envelope",
    )
    context = data[18:146]
    sections_count = num(data[4:8])
    if sections_count == 1:
        check(len(data) == 146, "unexpected context suffix")
        return context, []
    check(
        sections_count == 2 and len(data) >= 152 and data[146:148] == u(3, 2),
        "wrong vote section",
    )
    n = num(data[148:152])
    check(0 < n <= (len(data) - 152) // 163, "wrong group count")
    pairs, previous, position = [], None, 152
    for _ in range(n):
        check(position + 4 <= len(data), "short vote length")
        size = num(data[position : position + 4])
        position += 4
        check(position + size <= len(data), "short group")
        vote, indices = parse_item(data[position : position + size], seats)
        check(previous is None or vote > previous, "unordered or repeated statement")
        pairs.extend((vote, index) for index in indices)
        position += size
        previous = vote
    check(position == len(data), "trailing body bytes")
    return context, ordered(pairs)
