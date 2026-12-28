"""Import the old BLS prefix of a synthetic SHS trial from public native CE.

Each archive item is u64be(size) followed by one signed block. Supply the
18 state words for each non-genesis height in order. These readers check
encoding, commitments and internal linkage. The caller anchors the branch
and replays signatures, roster membership, voting weight and finality.
"""

from functools import lru_cache
from pathlib import Path

from eth_abi.exceptions import DecodingError
from eth_hash.auto import keccak
from pyblst import BlstP1Element as P1, BlstP2Element as P2

from finality.codec import h, root
from reader.codec import blob, check, num, u, uint
from . import native_relay as wire

# Rule 1 section limits, in native order through FAULTS. This prefix has no TXS.
_CAPS = {1: (1, 128), 2: (16, 2048), 3: (16, 6144), 4: (8, 6144), 5: (4, 4096)}
_CUTOVER = 288
_MAX_BLOCK = 16384
_P = int("1a0111ea397fe69a4b1ba7b6434bacd764774b84f38512bf6730d2a0f6b0f6241eabfffeb153ffffb9feffffffffaaab", 16)


def _sqrt(n):
    y = pow(n, (_P + 1) // 4, _P)
    check(y * y % _P == n % _P, "invalid BLS coordinate")
    return y


def _g2_y(x):
    # blst orders each Fp2 pair imaginary first. For x = a + bi, the
    # BLS12-381 twist has y^2 = x^3 + 4(1+i). Only public data enters here.
    a, b = num(x[48:]), num(x[:48])
    real = (a * (a * a - 3 * b * b) + 4) % _P
    imag = (b * (3 * a * a - b * b) + 4) % _P
    if not imag:
        if pow(real, (_P - 1) // 2, _P) == 1:
            return 0, _sqrt(real)
        return _sqrt(-real), 0
    norm = _sqrt(real * real + imag * imag)
    for sign in (norm, -norm):
        square = (real + sign) * ((_P + 1) // 2) % _P
        y = pow(square, (_P + 1) // 4, _P)
        if y and y * y % _P == square:
            z = imag * pow(2 * y, -1, _P) % _P
            check((y * y - z * z) % _P == real and 2 * y * z % _P == imag, "invalid BLS twist")
            return z, y
    raise ValueError("invalid BLS twist coordinate")


@lru_cache(maxsize=512)
def _affine(data):
    # pyblst validates the point but only exposes compressed serialization.
    # Serialize the accepted point in the same order as blst::serialize().
    check(len(data) in (48, 96), "wrong BLS length")
    group = P1 if len(data) == 48 else P2
    point = group.uncompress(data)
    check(point != group() and point.compress() == data, "invalid BLS point")
    x = bytes([data[0] & 31]) + data[1:]
    y = (_sqrt(num(x) ** 3 + 4),) if group is P1 else _g2_y(x)
    if ((y[0] or y[-1]) > _P // 2) != bool(data[0] & 32):
        y = tuple(-part % _P for part in y)
    return x + b"".join(u(part, 48) for part in y)


def entries(roster):
    """Return wire.entries tuples from the public roster without affine hints."""
    rows = roster["entries"]
    check(0 < len(rows) <= 32, "unsupported roster size")
    result = []
    for row in rows:
        key = blob(row["pubkey"], 48)
        kid = blob(row["keyId"])
        check(kid == h("KeyId.v1", 4, keccak(key)) and (not result or result[-1][3] < kid), "wrong key or order")
        point = _affine(key)
        if "uncompressed" in row:
            check(blob(row["uncompressed"], 96) == point, "different public key coordinates")
        active, first = row["active"], row["first"]
        check(type(active) is bool and type(first) is bool and not (active and first), "invalid roster flags")
        result.append((blob(row["account"]), active, first, kid, key, point, uint(row["weight"])))
    return result


def _body(data, header, slot, state):
    check(len(data) >= 8 and data[:4] == bytes.fromhex("41020001"), "wrong body schema")
    count = num(data[4:8])
    check(1 <= count <= len(_CAPS), "wrong section count")
    pos, previous = 8, 0
    sections, votes = [], []
    for index in range(count):
        check(pos + 6 <= len(data), "short section")
        section, n = num(data[pos:pos + 2]), num(data[pos + 2:pos + 6])
        pos += 6
        check(section > previous and section in _CAPS and (index or section == 1), "wrong section order or TXS")
        limit, capacity = _CAPS[section]
        check(0 < n <= limit, "wrong item count")
        leaves = []
        for _ in range(n):
            check(pos + 4 <= len(data), "short item length")
            size = num(data[pos:pos + 4])
            pos += 4
            check(0 < size <= capacity and pos + size <= len(data), "wrong item length")
            item = data[pos:pos + size]
            capacity -= size
            pos += size
            if section == 1:
                expected = u(slot) + u(state[3]) + u(state[4]) + u(state[3] // 86400000, 4) + u(1, 4) + header[56:120]
                check(size == 128 and item[:96] == expected, "different block context")
            elif section == 3:
                # ChainVote[152], committee bits, a CE list of u16 counts,
                # then exactly one compressed G2 signature per included vote.
                members = num(item[154:158])
                check(0 < members <= 4096 and size == 254 + 2 * members and num(item[152:154]), "wrong vote length")
                votes.append(item[-96:])
            leaves.append(h("BodyItem.v1", section, keccak(item)))
        sections.append(h("BodySectionLeaf.v1", section, root("BodySection.v1", leaves)))
        previous = section
    check(pos == len(data) and root("BodyRoot.v1", sections) == header[248:280], "different body commitment")
    return votes


def _frame(data, words, height, last_slot, previous, network):
    check(422 <= len(data) <= _MAX_BLOCK and data[:8] == bytes.fromhex("4103000141010001"), "wrong block schema")
    resources = num(data[322:326])
    end = 422 + 25 * resources
    check(resources <= 8 and end <= len(data), "wrong resource list")
    header, body = data[4:end], data[end:]
    check(num(header[312:316]) == len(body) and num(header[316:318]) == 1, "wrong body length or encoding")
    check(keccak(blob(words, 18 * 32)) == header[216:248], "different state commitment")
    try:
        state = wire.state(words)
    except DecodingError as exc:
        raise ValueError("malformed state words") from exc
    slot = num(header[40:48])
    check(last_slot < slot < _CUTOVER and state[4] == slot // 8, "wrong old duty slot")
    check(num(header[36:40]) == state[1] == 1 and state[2] == num(header[48:56]) == height, "wrong rule or height")
    check(state[0] == header[4:36] and (network is None or state[0] == network), "different network")
    check(previous is None or previous == header[56:88], "different parent")
    votes = _body(body, header, slot, state)
    fields = h("BlockHeaderFields.v1", state[0], 1, slot, height, header[56:88], header[88:120],
               keccak(header[120:216]), header[248:280], header[280:312], len(body), 1, keccak(header[318:-96]))
    block_root = h("BlockRoot.v1", 1, header[216:248], fields)
    frame = (data, state, _affine(header[120:216]), _affine(header[-96:]), [_affine(v) for v in votes], [])
    return frame, slot, block_root


def frames(archive_path, states):
    """Return wire.frame tuples for heights 1 through the supplied prefix."""
    check(isinstance(states, (list, tuple)) and 0 < len(states) < _CUTOVER, "wrong prefix length")
    result = []
    last_slot, parent, network = 0, None, None
    with Path(archive_path).open("rb") as stream:
        for height, words in enumerate(states, 1):
            size = stream.read(8)
            check(len(size) == 8 and 422 <= num(size) <= _MAX_BLOCK, "wrong archived block length")
            data = stream.read(num(size))
            check(len(data) == num(size), "short archived block")
            frame, last_slot, parent = _frame(data, words, height, last_slot, parent, network)
            network = frame[1][0]
            result.append(frame)
        check(not stream.read(1), "trailing archive data")
    return result
