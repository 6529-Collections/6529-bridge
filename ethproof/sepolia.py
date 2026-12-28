"""Offline Sepolia replay, one Gloas finality update in sync period 1447.

The checkpoint is an external trust assumption. On 2026-12-23 its root
matched ChainSafe /checkpointz/v1/beacon/slots at beaconstate-sepolia.chainsafe.io
and PublicNode /eth/v1/beacon/headers/11858112 at ethereum-sepolia-beacon-api.publicnode.com.
Those responses and PublicNode /eth/v1/beacon/genesis are retained solely
for comparison in checkpoint-11858112.json.gz. The proof in 12396413.json.gz
contains that Beacon API's light_client/bootstrap/{root} and
light_client/finality_update responses and the 23 Amsterdam header fields of
eth_getBlockByHash on ethereum-sepolia-rpc.publicnode.com. No network access
or clock refresh occurs on replay. No committee rotation or live route.

https://github.com/eth-clients/sepolia/blob/main/metadata/config.yaml
https://ethereum.github.io/consensus-specs/specs/gloas/light-client/sync-protocol/
https://github.com/ethereum/execution-specs/blob/master/src/ethereum/forks/amsterdam/blocks.py
"""

from dataclasses import dataclass
import gzip
import json
from pathlib import Path

from eth_hash.auto import keccak
from pyblst import BlstP1Element as P1, BlstP2Element as P2, final_verify, miller_loop
import rlp

from . import _unique
from .beacon import (DST, G1, PERIOD, branch, chunk, committee, decode_key,
                     digest, raw, require, root, schema, tree, uint)

GENESIS_TIME = 1_655_733_600
GENESIS_VALIDATORS_ROOT = bytes.fromhex(
    'd8ea171f3c94aea21ebc42a1ed61052acf3f9209c00e4efbaaddac09ed9b8078')
GLOAS_EPOCH = 353_024
GLOAS_VERSION = bytes.fromhex('90000076')
CHECKPOINT_SLOT = 11_858_112
CHECKPOINT_ROOT = bytes.fromhex(
    '019070ea9c22bd47ef4c1ea81a9a221baeb45ff1bfb496580e5d889ca7400dbc')
AS_OF_SLOT = 11_858_217  # 2026-12-23 13:23:28 UTC, rounded down to the active slot


@dataclass(frozen=True)
class FinalizedBlock:
    slot: int  # Finalized beacon slot, distinct from the execution slot.
    root: bytes
    execution_slot: int
    block_number: int
    timestamp: int
    block_hash: bytes
    state_root: bytes
    receipts_root: bytes


@dataclass(frozen=True)
class _Header:
    slot: int
    root: bytes
    state: bytes
    execution_hash: bytes


def _header(data):
    schema(data, 'beacon execution_block_hash execution_branch')
    b = data['beacon']
    schema(b, 'slot proposer_index parent_root state_root body_root')
    slot = uint(b['slot'])
    require(GLOAS_EPOCH <= slot // 32 and CHECKPOINT_SLOT <= slot <= AS_OF_SLOT,
            'outside historical Gloas window')
    # The Gloas opening is the bid's parent_block_hash, not the proposed payload.
    execution = root(data['execution_block_hash'])
    body = branch(execution, data['execution_branch'], 2856)
    require(body == root(b['body_root']), 'execution hash branch')
    state = root(b['state_root'])
    beacon = tree([chunk(slot), chunk(uint(b['proposer_index'])), root(b['parent_root']),
                   state, body])
    return _Header(slot, beacon, state, execution)


def _authenticate(aggregate, attested, keys):
    # Same Ethereum FastAggregateVerify and key checks as beacon.check_signature.
    # signature_slot - 1 is within the single Gloas window above.
    schema(aggregate, 'sync_committee_bits sync_committee_signature')
    bits = int.from_bytes(raw(aggregate['sync_committee_bits'], 64), 'little')
    require(bits.bit_count() * 3 >= 512 * 2, 'insufficient participation')
    key = P1()
    for i, encoded in enumerate(keys):
        if (bits >> i) & 1:
            key = key + decode_key(encoded)
    sig = raw(aggregate['sync_committee_signature'], 96)
    point = P2.uncompress(sig)
    require(key != P1() and point != P2() and point.compress() == sig, 'invalid aggregate')
    fork_data = digest(GLOAS_VERSION.ljust(32, b'\0') + GENESIS_VALIDATORS_ROOT)
    domain = b'\x07\0\0\0' + fork_data[:28]
    message = P2.hash_to_group(digest(attested.root + domain), DST)
    require(final_verify(miller_loop(key, message), miller_loop(G1, point)), 'invalid signature')


def _quantity(value, bits=64):
    require(type(value) is str and value.startswith('0x') and 3 <= len(value) <= 2 + bits // 4,
            'invalid quantity')
    n = int(value, 16)
    require(hex(n) == value, 'noncanonical quantity')
    return n


def _execution(e, final):
    schema(e, 'parentHash sha3Uncles miner stateRoot transactionsRoot receiptsRoot logsBloom '
           'difficulty number gasLimit gasUsed timestamp extraData mixHash nonce baseFeePerGas '
           'withdrawalsRoot blobGasUsed excessBlobGas parentBeaconBlockRoot requestsHash '
           'blockAccessListHash slotNumber')
    slot, timestamp = _quantity(e['slotNumber']), _quantity(e['timestamp'])
    number = _quantity(e['number'])
    state, receipts = root(e['stateRoot']), root(e['receiptsRoot'])
    header = rlp.encode([
        root(e['parentHash']), root(e['sha3Uncles']), raw(e['miner'], 20), state,
        root(e['transactionsRoot']), receipts, raw(e['logsBloom'], 256),
        _quantity(e['difficulty'], 256), number, _quantity(e['gasLimit']),
        _quantity(e['gasUsed']), timestamp, raw(e['extraData']), root(e['mixHash']),
        raw(e['nonce'], 8), _quantity(e['baseFeePerGas'], 256), root(e['withdrawalsRoot']),
        _quantity(e['blobGasUsed']), _quantity(e['excessBlobGas']),
        root(e['parentBeaconBlockRoot']), root(e['requestsHash']),
        root(e['blockAccessListHash']), slot,
    ])
    require(keccak(header) == final.execution_hash, 'Amsterdam header hash')
    require(CHECKPOINT_SLOT <= slot < final.slot and timestamp == GENESIS_TIME + slot * 12,
            'unexpected execution slot or time')
    return FinalizedBlock(final.slot, final.root, slot, number, timestamp, final.execution_hash,
                          state, receipts)


def _gloas(envelope):
    schema(envelope, 'version data')
    require(envelope['version'] == 'gloas', 'unexpected fork')
    return envelope['data']


def _verify(proof):
    schema(proof, 'bootstrap finality_update execution_header')
    b = _gloas(proof['bootstrap'])
    schema(b, 'header current_sync_committee current_sync_committee_branch')
    start = _header(b['header'])
    require(start.root == CHECKPOINT_ROOT and start.slot == CHECKPOINT_SLOT,
            'untrusted bootstrap')
    keys, leaf = committee(b['current_sync_committee'])
    require(branch(leaf, b['current_sync_committee_branch'], 2945) == start.state,
            'bootstrap committee branch')

    u = _gloas(proof['finality_update'])
    schema(u, 'attested_header finalized_header finality_branch sync_aggregate signature_slot')
    attested = _header(u['attested_header'])
    final = _header(u['finalized_header'])
    sig = uint(u['signature_slot'])
    require(start.slot < final.slot <= attested.slot < sig <= AS_OF_SLOT, 'slot order')
    require(sig // PERIOD == start.slot // PERIOD, 'unsupported committee transition')
    require(branch(final.root, u['finality_branch'], 735) == attested.state, 'finality branch')
    _authenticate(u['sync_aggregate'], attested, keys)
    return _execution(proof['execution_header'], final)


def _load():
    path = Path(__file__).with_name('sepolia') / '12396413.json.gz'
    with gzip.open(path) as source:
        data = source.read(100_001)
    require(len(data) <= 100_000, 'oversized fixture')
    return json.loads(data.decode('utf8'), object_pairs_hook=_unique)


def finalized_block() -> FinalizedBlock:
    """Authenticate the bundled historical Sepolia block under the pinned checkpoint."""
    block = _verify(_load())
    require(block.block_number == 12_396_413, 'unexpected historical block')
    return block


if __name__ == '__main__':
    block = finalized_block()
    print(f'Sepolia finalized beacon slot {block.slot}, root 0x{block.root.hex()}')
    print(f'Execution slot {block.execution_slot}, block {block.block_number}, '
          f'hash 0x{block.block_hash.hex()}, timestamp {block.timestamp}')
    print(f'State root 0x{block.state_root.hex()}, receipts root 0x{block.receipts_root.hex()}')
