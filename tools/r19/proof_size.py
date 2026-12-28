"""Input sizes for the lab. Floors exclude ABI and contract execution.

Compare hypothetical single transactions carrying just the indicated bytes.
This does not supply a destination verifier, gas estimate or quote.
"""

EXECUTION_CAP = 2**24


def floor(data):
    """Prague, as in the local Foundry profile."""
    zeros = data.count(b"\x00")
    return 21000 + 10 * (zeros + 4 * (len(data) - zeros))


def amsterdam_floor(size):
    """Ordinary zero-value call to another address with no access list.

    See ethereum/execution-specs at 16898000911c1e3caa57be08509536c10ae92d3e,
    forks/amsterdam/transactions.py and vm/gas.py. All bytes cost four
    floor tokens. Include the sender and recipient base costs once.
    """
    if type(size) is not int or size < 0:
        raise ValueError("expected a byte count")
    return 12000 + 3000 + 16 * 4 * size


def sizes(signatures, proof_bytes):
    records = tuple(signatures)
    if not records or not proof_bytes or any(
        len(pk) != 40 or len(message) != 40 or len(signature) != 2264
        for pk, message, signature in records
    ):
        raise ValueError("expected complete test signatures and a proof")
    raw = b"".join(signature for _, _, signature in records)
    claims = b"".join(pk + message for pk, message, _ in records)
    return dict(raw_bytes=len(raw), raw_floor=floor(raw), proof_bytes=len(proof_bytes),
                proof_floor=floor(proof_bytes), claim_bytes=len(claims),
                with_claims_floor=floor(proof_bytes + claims))
