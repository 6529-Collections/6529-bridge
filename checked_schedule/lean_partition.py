"""Compare direct and recursive proofs for the same prefix of public votes.

A prefix is a size experiment. It has no quorum or authority. The expected
key/message list is provided again when each proof is checked.
"""

import argparse
import json
from pathlib import Path

from reader.codec import check
from tools.r19.proof_size import EXECUTION_CAP, amsterdam_floor, sizes
from tools.r19.sync_signer import LeanReference
from .lean_roster import BATCH, clock, elapsed, prove, verify_proof
from .lean_weighted import inputs


def compare(binding, signatures, count):
    check(count in (4, BATCH) and len(signatures) >= count, "insufficient prefix")
    votes = signatures[:count]
    keys = [key for key, _, _ in votes]
    message = votes[0][1]
    check(all(vote[1] == message for vote in votes), "expected one duty")
    for batch in (count, count // 2, count // 4):
        start = clock()
        proof, child_proofs = prove(binding, votes, batch)
        ready = clock()
        verify_proof(binding, proof, keys, message)
        done = clock()
        metrics = sizes(votes, proof)
        floor = amsterdam_floor(len(proof))
        yield dict(votes=count, batch=batch, child_proofs=child_proofs,
                   prove=elapsed(start, ready), verify=elapsed(ready, done),
                   amsterdam_proof_floor=floor, headroom=EXECUTION_CAP - floor,
                   **metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("pin", type=bytes.fromhex)
    parser.add_argument("duty", type=bytes.fromhex)
    parser.add_argument("--count", type=int, choices=(4, BATCH), default=BATCH)
    args = parser.parse_args()
    _, _, _, signatures = inputs(args.directory, args.pin, args.duty)
    binding = LeanReference().binding
    binding.setup(2)
    binding.set_low_memory(True)
    for row in compare(binding, signatures, args.count):
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
