"""Measure native leanVM aggregation on fresh, synthetic single-duty rosters.

Run as a module with the optional native binding. Timings are in seconds.
Each prefix reuses the earlier public signatures and gets a new proof. No
validator enrollment, voting power, finality or EVM verification is tested.
"""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from tools.r19.proof_size import sizes
from tools.r19.sync_signer import LeanReference, TrialSigner

PREFIXES = (6, 64, 128, 256, 512, 1024, 4096, 13796)
DOMAIN = b"6529.lab.roster.v1:"
# A single 13,796-signature node exceeds the v0.26.0 budget. Use the
# largest measured direct prefix as the batch size for that profile.
BATCH = 4096


def clock():
    return perf_counter(), process_time()


def elapsed(start, end):
    return {"wall_s": end[0] - start[0], "cpu_s": end[1] - start[1]}


def verify_proof(binding, data, roster, message):
    """Supply the complete expected roster independently of the prover's output."""
    if not roster or len(set(roster)) != len(roster):
        raise ValueError("expected distinct seats")
    expected = sorted((key, message) for key in roster)
    decoded = binding.Aggregate.from_bytes(data, xmss_claims=expected)
    if sorted(decoded.xmss_claims) != expected or decoded.sphincs_claims:
        raise ValueError("different roster claims")


def prove(binding, signatures, batch):
    if len(signatures) <= batch:
        return binding.aggregate(xmss=signatures).to_bytes(), 0
    children = [binding.aggregate(xmss=signatures[i:i + batch])
                for i in range(0, len(signatures), batch)]
    return binding.aggregate(children=children).to_bytes(), len(children)


def measure(scratch, through):
    if through not in PREFIXES:
        raise ValueError("unknown roster size")
    reference = LeanReference()
    binding = reference.binding
    binding.setup(2)
    binding.set_low_memory(True)
    message = DOMAIN + os.urandom(40 - len(DOMAIN))
    roster, signatures = [], []
    started = clock()
    for count in PREFIXES:
        first = len(roster)
        before = clock()
        for _ in range(first, count):
            with TemporaryDirectory(dir=scratch) as work:
                with closing(TrialSigner(reference, 0, 0, work)) as signer:
                    roster.append(signer.public_key)
                    signatures.append((signer.public_key, message, signer.sign(0, message)))
        if reference.accepted != count or len(set(roster)) != count:
            raise ValueError("incomplete synthetic roster")
        ready = clock()
        proof, children = prove(binding, signatures, BATCH)
        proved = clock()
        verify_proof(binding, proof, roster, message)
        verified = clock()
        metrics = sizes(signatures, proof)
        yield dict(seats=count, claims=count, added=count - first, child_proofs=children,
                   binding=binding.__version__, protocol=binding.PROTOCOL_VERSION,
                   prepare_added=elapsed(before, ready), prove_and_encode=elapsed(ready, proved),
                   verify_claims=elapsed(proved, verified), cumulative=elapsed(started, clock()),
                   **metrics)
        if count == through:
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scratch", type=Path, help="Existing private directory for temporary journals")
    parser.add_argument("--through", type=int, choices=PREFIXES, default=1024)
    args = parser.parse_args()
    for row in measure(args.scratch, args.through):
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
