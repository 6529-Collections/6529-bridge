"""Offline replay of the Sepolia NIC recovery pilot.

Receipt time uses the inclusion block timestamp. The expiry reported here is
as of one verified later finalized block. It says nothing about the first
instant a provider could have reported finality.
"""

import json

from reader.codec import check
from . import sepolia_receipts as transactions
from . import sepolia_storage as state


def _one(receipts, emitter, kind, root):
    matches = [(tx, log) for tx in receipts for log in tx.logs
               if log.emitter == emitter and log.topics[0] == kind and log.topics[2] == root]
    check(len(matches) == 1, "missing or conflicting receipt")
    return matches[0]


def join(block, observations, receipts):
    """Join two independently verified histories on each exact source root."""
    rows = []
    for sample in observations:
        accepted, event = _one(receipts, transactions.STREAM, transactions.ACCEPTED, sample.root)
        check(sample.accepted == accepted.timestamp == int.from_bytes(event.data, "big"),
              "inconsistent acceptance time")
        publication = None
        if any(log.emitter == transactions.FRESH and log.topics[2] == sample.root
               for tx in receipts for log in tx.logs):
            tx, log = _one(receipts, transactions.FRESH, transactions.OBSERVED, sample.root)
            check(log.topics[3] == sample.principal and int.from_bytes(log.topics[1], "big") == sample.height
                  and int.from_bytes(log.data[:32], "big", signed=True) == sample.rating
                  and accepted.block_number <= tx.block_number <= block.block_number
                  and accepted.timestamp <= tx.timestamp <= block.timestamp, "inconsistent published score")
            age = tx.timestamp - sample.scheduled
            check(age <= state.MAX_AGE, "publication after expiry")
            publication = dict(block=tx.block_number, tx="0x" + tx.transaction_hash.hex(),
                               age_s=age, remaining_s=state.MAX_AGE - age)
        rows.append(dict(height=sample.height, nic=sample.rating, source_root="0x" + sample.root.hex(),
                         accepted_block=accepted.block_number, age_at_acceptance_s=sample.accepted - sample.scheduled,
                         publication=publication))
    check(sum(r["publication"] is not None for r in rows) ==
          sum(log.emitter == transactions.FRESH for t in receipts for log in t.logs), "unmatched application logs")
    age = block.timestamp - observations[-1].scheduled
    check(age >= 0 and rows[-1]["publication"] is not None, "inconsistent last published score")
    return dict(chain_id=11155111, verified_block=block.block_number, verified_hash="0x" + block.block_hash.hex(),
                lifetime_s=state.MAX_AGE, last_age_at_verified_block_s=age, expired=age > state.MAX_AGE,
                transactions=len(receipts), gas=sum(tx.gas_used for tx in receipts),
                fee_wei=sum(tx.fee_wei for tx in receipts), scores=rows)


def report():
    block, observations = state.verified()
    receipt_block, receipts = transactions.verified()
    check(block == receipt_block, "receipt proof and storage proof end at different blocks")
    return join(block, observations, receipts)


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
