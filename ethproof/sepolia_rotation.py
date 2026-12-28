"""Offline Sepolia Gloas committee handover. No live clock or persistent client.

Trusted start on 2026-12-21 at 19:26:24 UTC. PublicNode's Sepolia Beacon API
served /eth/v1/beacon/headers/11845632, light_client/bootstrap/{root} and
light_client/updates?start_period=1446&count=2 on 2026-12-23. The pinned root
also appears as parentBeaconBlockRoot in Sepolia execution block 12384902,
read independently via eth_getBlockByNumber on sepolia.gateway.tenderly.co.
These observations cannot establish the trustworthiness of the checkpoint.

The narrow profile requires finality, a supermajority and a single period
for each update's finalized, attested and signature slots. No force updates,
optimistic path, unattended checkpoint refresh or weak-subjectivity estimate.
Period 1448 is reserved for a separate future offline capture under Gloas.

https://ethereum.github.io/consensus-specs/specs/altair/light-client/sync-protocol/
https://ethereum.github.io/consensus-specs/specs/gloas/light-client/sync-protocol/
https://github.com/eth-clients/sepolia/blob/main/metadata/config.yaml
"""

from dataclasses import dataclass, field
import gzip
import json
from pathlib import Path

from . import _unique, sepolia
from .beacon import PERIOD, branch, chunk, committee, require, root, schema, tree, uint

START_SLOT = 11_845_632
START_ROOT = bytes.fromhex(
    '4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0')
END_SLOT = 1449 * PERIOD  # Exclusive local profile limit, not a predicted fork.
FIXTURES = Path(__file__).with_name('sepolia-rotation')


@dataclass(frozen=True)
class Store:
    """Trusted in-process state. Never accept a serialized store from a witness."""

    head: sepolia._Header
    current_keys: tuple[bytes, ...] = field(repr=False)
    next_keys: tuple[bytes, ...] | None = field(default=None, repr=False)

    @property
    def period(self):
        return self.head.slot // PERIOD


def _header(data):
    # The original Sepolia verifier is intentionally tied to a different slot window.
    schema(data, 'beacon execution_block_hash execution_branch')
    b = data['beacon']
    schema(b, 'slot proposer_index parent_root state_root body_root')
    slot = uint(b['slot'])
    require(slot // 32 >= sepolia.GLOAS_EPOCH and START_SLOT <= slot < END_SLOT,
            'unsupported Gloas slot')
    execution = root(data['execution_block_hash'])
    body = branch(execution, data['execution_branch'], 2856)
    require(body == root(b['body_root']), 'execution hash branch')
    state = root(b['state_root'])
    beacon = tree([chunk(slot), chunk(uint(b['proposer_index'])), root(b['parent_root']),
                   state, body])
    return sepolia._Header(slot, beacon, state, execution)


def _bootstrap(envelope):
    b = sepolia._gloas(envelope)
    schema(b, 'header current_sync_committee current_sync_committee_branch')
    start = _header(b['header'])
    require(start.slot == START_SLOT and start.root == START_ROOT, 'untrusted bootstrap')
    keys, leaf = committee(b['current_sync_committee'])
    require(branch(leaf, b['current_sync_committee_branch'], 2945) == start.state,
            'bootstrap committee branch')
    return Store(start, keys)


def advance(store: Store, envelope: dict, *, current_slot: int) -> Store:
    """Return a new state only after full verification. The caller supplies its clock."""
    require(type(current_slot) is int and store.head.slot <= current_slot < END_SLOT,
            'unsupported clock')
    u = sepolia._gloas(envelope)
    has_next = type(u) is dict and 'next_sync_committee' in u
    schema(u, 'attested_header finalized_header finality_branch sync_aggregate signature_slot'
           + (' next_sync_committee next_sync_committee_branch' if has_next else ''))
    attested = _header(u['attested_header'])
    final = _header(u['finalized_header'])
    sig = uint(u['signature_slot'])
    require(store.head.slot <= final.slot <= attested.slot < sig <= current_slot, 'slot order')
    period = sig // PERIOD
    require(final.slot // PERIOD == attested.slot // PERIOD == period,
            'unsupported boundary update')
    if final.slot == store.head.slot:
        # A period's best update can finalize the bootstrap itself. Accept only
        # when learning an authenticated successor for the first time.
        require(final.root == store.head.root, 'conflicting finality')
        require(has_next and store.next_keys is None, 'no progress')
    if period == store.period:
        signing = store.current_keys
        successor = store.next_keys
    else:
        require(period == store.period + 1 and store.next_keys is not None,
                'missing committee transition')
        signing = store.next_keys
        successor = None

    require(branch(final.root, u['finality_branch'], 735) == attested.state,
            'finality branch')
    if has_next:
        keys, leaf = committee(u['next_sync_committee'])
        require(branch(leaf, u['next_sync_committee_branch'], 2946) == attested.state,
                'next committee branch')
        require(successor is None or successor == keys, 'committee disagreement')
        successor = keys
    # The supplied successor never signs this update.
    sepolia._authenticate(u['sync_aggregate'], attested, signing)
    return Store(final, signing, successor)


def _load():
    with gzip.open(FIXTURES / 'periods-1446-1447.json.gz') as source:
        data = source.read(200_001)
    require(len(data) <= 200_000, 'oversized fixture')
    return json.loads(data.decode('utf8'), object_pairs_hook=_unique)


def replay() -> tuple[Store, sepolia.FinalizedBlock]:
    """Reach the historical execution block using only the period 1446 bootstrap."""
    proof = _load()
    schema(proof, 'bootstrap updates')
    updates = proof['updates']
    require(type(updates) is list and len(updates) == 2, 'update count')
    store = _bootstrap(proof['bootstrap'])
    for period, update in enumerate(updates, 1446):
        store = advance(store, update, current_slot=sepolia.AS_OF_SLOT)
        require(store.period == period and store.next_keys is not None, 'incomplete handover')

    # Reuse just the finality and execution witnesses. The original period 1447
    # bootstrap is deliberately excluded from the authentication path here.
    historical = sepolia._load()
    store = advance(store, historical['finality_update'], current_slot=sepolia.AS_OF_SLOT)
    block = sepolia._execution(historical['execution_header'], store.head)
    require(block.block_number == 12_396_413, 'unexpected historical block')
    return store, block


def verify_period_1448(envelope: dict, execution_header: dict, *, current_slot: int):
    """Replay and verify a separately captured period 1448 finality and Amsterdam header."""
    prior, _ = replay()
    updated = advance(prior, envelope, current_slot=current_slot)
    require(updated.period == 1448, 'expected period 1448')
    return updated, sepolia._execution(execution_header, updated.head)


if __name__ == '__main__':
    state, result = replay()
    print(f'Sepolia period {START_SLOT // PERIOD} to {state.period}, '
          f'finalized slot {result.slot}, root 0x{result.root.hex()}')
    print(f'Execution block {result.block_number}, hash 0x{result.block_hash.hex()}, '
          f'state root 0x{result.state_root.hex()}')
