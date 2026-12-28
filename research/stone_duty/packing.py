"""Canonical, lossless transport for the masked words in a local Stone v2 wire."""

from reader.codec import check


def compress(source):
    size = len(source)
    check(
        size % 32 == 0 and 64 <= size <= 8192 * 32 and source[-24:] == bytes(24),
        "proof framing",
    )
    length = size // 32 - 1
    flags = [0] * ((length + 255) // 256)
    payload = bytearray()
    for index in range(length):
        start = 8 + 32 * index
        word = source[start : start + 32]
        if word[-12:] == bytes(12):
            flags[index // 256] |= 1 << (index % 256)
            word = word[:20]
        payload.extend(word)
    return source[:8] + b"".join(n.to_bytes(32, "big") for n in flags) + payload


def expand(packed, words):
    check(2 <= words <= 8192, "proof length")
    offset = 8 + 32 * ((words + 254) // 256)
    check(offset <= len(packed), "short masks")
    flags = [int.from_bytes(packed[i : i + 32], "big") for i in range(8, offset, 32)]
    raw = bytearray(packed[:8])
    for index in range(words - 1):
        width = 20 if flags[index // 256] & (1 << (index % 256)) else 32
        check(offset + width <= len(packed), "short word")
        raw.extend(packed[offset : offset + width])
        raw.extend(bytes(32 - width))
        offset += width
    raw.extend(bytes(24))
    check(len(packed) == offset and compress(raw) == packed, "noncanonical encoding")
    return bytes(raw)


def evidence(wire):
    proof = bytes.fromhex(wire["proof"])
    packed = compress(proof)
    check(expand(packed, wire["proofWords"]) == proof, "round trip")
    values = [*wire["params"], *wire["p"], wire["z"], wire["alpha"]]
    return (
        bytes([len(wire["params"])])
        + b"".join(n.to_bytes(32, "big") for n in values)
        + packed
    )
