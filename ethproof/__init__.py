"""Prove a log against a locally anchored light client. No live bridge route."""

import json
from dataclasses import dataclass

from .beacon import Anchor, digest, finalize, header, require, schema
from .receipts import Log, receipt_log

# Test identifiers, deliberately outside Ethereum's signing domain. Every private
# key for this committee can be reproduced by anyone. Never use for real assets.
TEST_ANCHOR = Anchor(
    bytes.fromhex('a7c79971851f09defed21167a49fa32e272c1261fb60c2e36fd0ee405a818548'),
    digest(b'6529/bridge/ethereum/synthetic/genesis'))
TEST_SLOT = 15_412_000


@dataclass(frozen=True)
class VerifiedLog(Log):
    block_number: int
    block_hash: bytes
    parent_hash: bytes
    receipt_index: int
    log_index: int
    slot: int
    finalized_slot: int
    finalized_root: bytes


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def verify(proof, anchor: Anchor, current_slot: int) -> VerifiedLog:
    """Treat the anchor and current slot as local state, never as fields of a proof."""
    if type(proof) is bytes:
        require(len(proof) <= 2_000_000, "oversized witness")
        try:
            proof = json.loads(proof.decode('utf8'), object_pairs_hook=_unique)
        except RecursionError as exc:
            raise ValueError("JSON depth") from exc
    schema(proof, "bootstrap updates ancestors receipt_index log_index nodes")
    final = finalize(proof['bootstrap'], proof['updates'], anchor, current_slot)
    ancestors = proof['ancestors']
    require(type(ancestors) is list and len(ancestors) <= 128, "ancestor count")
    target = final
    for data in ancestors:
        prior = header(data)
        require(prior.root == target.parent and prior.slot < target.slot and
                prior.block_number + 1 == target.block_number and
                prior.block_hash == target.parent_hash, "broken block ancestry")
        target = prior
    receipt, index = proof['receipt_index'], proof['log_index']
    event = receipt_log(target.receipts_root, receipt, index, proof['nodes'])
    return VerifiedLog(event.emitter, event.topics, event.data, target.block_number,
                       target.block_hash, target.parent_hash, receipt, index, target.slot,
                       final.slot, final.root)
