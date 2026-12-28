"""Encode native rows for the local V29 verifier. No authority is implied."""

from eth_hash.auto import keccak

from reader.codec import check


def pairs(rows):
    """The plan hashes this flat sequence, including accounts in native ID order."""
    data = b"".join(key + account for account, _, _, _, key, _, _ in rows)
    check(len(data) == 80 * len(rows), "compressed keys and accounts")
    return data


def order(rows):
    """Supply the unique secondary index. The verifier independently checks it."""
    indexes = sorted(range(len(rows)), key=lambda i: (rows[i][0], rows[i][3]))
    return b"".join(i.to_bytes(2, "big") for i in indexes)


def weights(rows):
    return b"".join(
        weight.to_bytes(8, "big") + bytes([int(first) | (int(active) << 1)])
        for _, active, first, _, _, _, weight in rows
    )


def identity(rows):
    return keccak(pairs(rows))


def pages(rows):
    for i in range(0, len(rows), 32):
        yield b"".join(
            key + account + affine
            for account, _, _, _, key, affine, _ in rows[i:i+32]
        )


def page_data(rows):
    return bytes(1) + b"".join(
        kid + account + affine
        for account, _, _, kid, _, affine, _ in rows
    )
