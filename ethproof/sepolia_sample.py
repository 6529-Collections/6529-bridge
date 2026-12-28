"""Prove Sepolia chain membership for the public settlement sample.

The original poll times, reported finality times, elapsed times and RPC
head sightings are observer metadata. This later proof authenticates only
the execution numbers, hashes and block timestamps, including the reported
confirming blocks. It does not prove when any observer learned of finality.

The gzip payload is RLP([JSON finality_update, descending Amsterdam headers]).
PublicNode's Sepolia beacon API supplied the Gloas update on 2026-12-23.
Its execution RPC supplied headers via eth_getBlockByHash and eth_getBlockByNumber.
The earlier 629 headers are read from the existing receipt witness.
"""

from dataclasses import dataclass
import gzip
from hashlib import sha256
import json
from pathlib import Path

from eth_hash.auto import keccak

from . import _unique, sepolia_receipts as receipts, sepolia_rotation as rotation
from .beacon import require, root, schema
from .receipts import _rlp
from .sepolia import FinalizedBlock

AS_OF_SLOT = 11_858_374  # 2026-12-23 13:54:56 UTC
LAST = 12_396_568
SAMPLE = Path(__file__).resolve().parents[1] / 'fixtures' / 'r19' / 'settlement'
# Pin the sample selection separately from the chain proof. Ordered pairs of
# included and confirming block numbers, each an eight-byte big-endian uint.
SELECTION = '9dd85b1624a5e637ac701ea1106a11775aea80e598353911b65a3a9661b22ac1'


@dataclass(frozen=True)
class Sample:
    head: FinalizedBlock
    included: tuple[int, ...]
    confirming: tuple[int, ...]


def _load():
    with gzip.open(rotation.FIXTURES / 'sample-12396568.rlp.gz') as source:
        data = source.read(150_001)
    require(len(data) <= 150_000, 'oversized sample proof')
    proof = _rlp(data)
    require(type(proof) is list and len(proof) == 2 and type(proof[0]) is bytes,
            'sample proof shape')
    return json.loads(proof[0].decode('utf8'), object_pairs_hook=_unique), proof[1]


def _history(update, extension, previous):
    state, prior = rotation.replay()
    final = rotation.advance(state, update, current_slot=AS_OF_SLOT).head
    require(type(extension) is list and len(extension) == LAST - prior.block_number,
            'extension length')
    require(type(previous) is list and previous and type(previous[0]) is bytes and
            keccak(previous[0]) == prior.block_hash, 'previous head')
    require(type(extension[0]) is bytes and keccak(extension[0]) == final.execution_hash,
            'finalized execution hash')
    fields = _rlp(extension[0])
    require(type(fields) is list and len(fields) == 23, 'Amsterdam header')
    slot = receipts._number(fields[22])
    require(prior.slot <= slot < final.slot, 'execution slot')
    head = FinalizedBlock(final.slot, final.root, slot, LAST, receipts._number(fields[11]),
                          final.execution_hash, fields[3], fields[5])
    # Validate the entire joined chain, including the link to the earlier
    # independently verified head. Each timestamp must match its execution slot.
    encoded = extension + previous
    history = receipts._headers(head, encoded)
    return head, {n: (keccak(encoded[LAST - n]), receipts._number(header[11]))
                  for n, header in history.items()}


def _rows(name):
    lines = (SAMPLE / name).read_bytes().splitlines()
    require(len(lines) == 120, 'sample row count')
    return [json.loads(line, object_pairs_hook=_unique) for line in lines]


def _member(record, history):
    schema(record, 'n hash time')
    number, timestamp = record['n'], record['time']
    require(type(number) is int and type(timestamp) is int and
            history.get(number) == (root(record['hash']), timestamp), 'sample block mismatch')
    return number


def _check(head, history, included, confirmed):
    require(len(included) == len(confirmed) == 120, 'sample row count')
    blocks, heads = [], []
    selected = sha256()
    for row, report in zip(included, confirmed, strict=True):
        require(type(row) is dict and type(report) is dict, 'sample row')
        block = _member(row.get('block'), history)
        require(_member(report.get('block'), history) == block, 'confirmation row mismatch')
        confirming = _member(report.get('finalBlock'), history)
        require(block <= confirming, 'confirmation order')
        selected.update(block.to_bytes(8, 'big') + confirming.to_bytes(8, 'big'))
        blocks.append(block)
        heads.append(confirming)
    require(len(set(blocks)) == 120 and len(set(heads)) == 20 and
            selected.hexdigest() == SELECTION, 'unexpected sample selection')
    return Sample(head, tuple(blocks), tuple(sorted(set(heads))))


def verified() -> Sample:
    """Authenticate the fixed sample without treating poll times as consensus evidence."""
    head, history = _history(*_load(), receipts._load()[0])
    return _check(head, history, _rows('included.jsonl'), _rows('confirmed.jsonl'))


if __name__ == '__main__':
    sample = verified()
    print(f'Sepolia finalized slot {sample.head.slot}, execution block {sample.head.block_number}, '
          f'hash 0x{sample.head.block_hash.hex()}')
    print(f'Verified numbers, hashes and block timestamps for {len(sample.included)} sampled '
          f'blocks and {len(sample.confirming)} distinct confirming heads.')
    print('Poll times and observed finality delays remain unverified observer metadata.')
