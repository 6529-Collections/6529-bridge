"""Refusal checks with the pinned two-day archive and external local receipt."""

import sys
from dataclasses import replace

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.model import OBS

from .day2 import _match, audit, read_receipt


def controls(directory, receipt):
    review = audit(directory)
    observation, accepted = read_receipt(receipt)
    check(_match(review, observation, accepted) == review.current, "positive control")
    count = 0

    def refuse(source, observed, digest):
        nonlocal count
        try:
            _match(source, observed, digest)
        except ValueError:
            count += 1
            return
        raise ValueError("unexpected acceptance")

    refuse(review, observation, bytes(32))
    encoded = encode([OBS], [observation])
    # Even internally consistent changes to one field must miss the exact V24 trial.
    for end in range(31, len(encoded), 32):
        different = encoded[:end] + bytes([encoded[end] ^ 1]) + encoded[end + 1 :]
        (changed,) = decode([OBS], different)
        refuse(review, changed, keccak(different))

    refuse(replace(review, current=review.previous), observation, accepted)
    refuse(replace(review, plan_proof=review.roster_proof), observation, accepted)
    refuse(replace(review, roster_proof=review.plan_proof), observation, accepted)
    return count


if __name__ == "__main__":
    print("refusals", controls(*sys.argv[1:]))
