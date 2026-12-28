"""Offline proof of the 16 public Sepolia recovery calls in docs/r19/recovery.md.

The gzip fixture is RLP([descending raw Amsterdam headers, paths]). Each
path triple holds raw trie nodes for a transaction, its receipt and (unless
first in its block) the previous receipt. Rebuilt from eth_getBlockByNumber
and eth_getBlockReceipts on ethereum-sepolia-rpc.publicnode.com. Only the
public transaction bodies on the selected paths are retained.

The pinned light client authenticates the head. Ethereum execution validity
is assumed. Every header from 12,395,785 through 12,395,810 excludes the
FreshNic Observed event for this principal and height 36 checkpoint root.
That exclusion says nothing about other topics, attempted calls, a score's
current validity or authority to act.
"""

from dataclasses import dataclass
import gzip
from pathlib import Path

from eth_hash.auto import keccak

from .beacon import require
from .receipts import Log, _proof_value, _rlp, receipt_log
from .sepolia import GENESIS_TIME, finalized_block

# Pin the intended history independently of the witness. Receipt leaves do
# not contain transaction hashes, so open both tries at the very same index.
CALLS = (
    (12_395_785, 225, '99d362b813f9d18cb3e966efd86fe816f3018836c0c2728a70dff4f3d6bc2a13'),
    (12_395_786,  34, '9ffe9b258dc11497ce0c645ad9ad66edc033741c0ac0cd6c29f8936549262324'),
    (12_395_787,  97, '51d5c8a9b14c9e0b86439bb6070814d5d81dc212e7dba3f7c0a681e1a9662a96'),
    (12_395_788,  92, '1480d391fdde0cf46e406743dcf59b42b58b283627d7f8e37873458382ad97a6'),
    (12_395_790,  76, '17379e2d1f41f071c7295bd13ce1849432fa0b21867a51de7fd0b96528485b7a'),
    (12_395_791, 110, 'cbc15af4e5c84c334304e4611c01f8aa359ae4302c6f58f891706e7274c51d3b'),
    (12_395_792,   0, '55b0e60147ef5fbf5cf023e8f3f5dd553f08c3b3d437838f70e38e1c0d5f0f21'),
    (12_395_797, 128, '49025942267c8dc0081e41c5d36de7de8e11ec369877c071ef816de816dffd78'),
    (12_395_798,  76, '67d34de0f0f55deb4131e18411c877cc041d4232aa472f67f2fbed53b7af8def'),
    (12_395_800, 100, '9c863ec8270d2be400f0342a0ab309bec3442786d1f71127248cae221f1e9e1d'),
    (12_395_803,  58, '0ead29a6d184dfdda860178a040331f59f86524a793acbefe8c16df4beacc7e9'),
    (12_395_805,  73, '31e4bf9bea557886332d6c8901cd02d6beaa3ccab8efd73ec3f7917390e50ebf'),
    (12_395_806, 114, 'c280e4c35b09655414936a2feec6f214c5e5960ca720b84c360520dacf269985'),
    (12_395_808, 102, '2a81a02019afc1daab79ce8c843aebafa76b0e1888414e79bdc7f0144fa41db2'),
    (12_395_809,  79, '2413d7a1c7fbbfb6577355cec3ca9e3e4efcdc5b46269ad55c06a1480c8ddc28'),
    (12_395_810,  94, '0b90be497fc32e4d37ddc7eeda4d1a33ad1c16d142bc7fc5d44e8174326580da'),
)
FRESH = bytes.fromhex('dabc784acf30035a23aeaa9f52e69ac4c42ed3f0')
STREAM = bytes.fromhex('ee9007523e856838716b1625321c1d615b003047')
PRINCIPAL = bytes.fromhex('93228bbc5368b657fb91d2d5f91d62a3c325f2f9bf736722c5fbfaa291df25d1')
OBSERVED = keccak(b'Observed(uint64,bytes32,bytes32,int128,bool)')
REPLAYED = keccak(b'Replayed(uint64,bytes32)')
ACCEPTED = keccak(b'AcceptedFixture(uint64,bytes32,uint64)')
OPENED = keccak(b'OpenedRoster(uint32,bytes32)')


@dataclass(frozen=True)
class Receipt:
    block_number: int
    timestamp: int
    transaction_index: int
    transaction_hash: bytes
    gas_used: int
    fee_wei: int
    logs: tuple[Log, ...]


def _number(value):
    require(type(value) is bytes and len(value) <= 32 and not value.startswith(b'\0'),
            'noncanonical integer')
    return int.from_bytes(value, 'big')


def _headers(block, headers):
    count = block.block_number - CALLS[0][0] + 1
    require(type(headers) is list and len(headers) == count, 'header count')
    expected = block.block_hash
    previous = block.timestamp + 1
    result = {}
    for offset, encoded in enumerate(headers):
        require(type(encoded) is bytes and keccak(encoded) == expected, 'parent hash')
        fields = _rlp(encoded)
        require(type(fields) is list and len(fields) == 23, 'Amsterdam header')
        number = block.block_number - offset
        timestamp = _number(fields[11])
        require(_number(fields[8]) == number and timestamp < previous and
                timestamp == GENESIS_TIME + 12 * _number(fields[22]), 'header order')
        result[number] = fields
        previous, expected = timestamp, fields[0]
    return result


def _nodes(path):
    require(type(path) is list and all(type(n) is bytes for n in path), 'trie path')
    return ['0x' + node.hex() for node in path]


def _previous_gas(root, index, path):
    if not index:
        require(path == [], 'unexpected previous receipt')
        return 0
    value = _proof_value(root, index - 1, _nodes(path))
    # A failed predecessor contributes gas too. Its type can differ.
    require(value and (value[0] in (1, 2, 3, 4) or value[0] >= 0xc0), 'previous receipt type')
    fields = _rlp(value if value[0] >= 0xc0 else value[1:])
    require(type(fields) is list and len(fields) == 4, 'previous receipt')
    return _number(fields[1])


def _receipt(header, call, paths):
    number, index, digest = call
    require(type(paths) is list and len(paths) == 3, 'path count')
    # Every target is an EIP-1559 transaction. As with receipts, no node
    # on a signed transaction inclusion path is small enough for inlining.
    tx = _proof_value(header[4], index, _nodes(paths[0]))
    require(tx[:1] == b'\x02' and keccak(tx).hex() == digest, 'transaction hash')
    fields = _rlp(tx[1:])
    require(type(fields) is list and len(fields) == 12 and _number(fields[0]) == 11155111,
            'Sepolia transaction')
    priority, maximum, base = _number(fields[2]), _number(fields[3]), _number(header[15])
    price = min(maximum, base + priority)

    root = header[5]
    nodes = _nodes(paths[1])
    value = _proof_value(root, index, nodes)
    require(value[:1] == b'\x02', 'receipt type')
    result = _rlp(value[1:])
    require(type(result) is list and len(result) == 4 and result[0] == b'\x01'
            and type(result[3]) is list, 'successful receipt required')
    gas = _number(result[1]) - _previous_gas(root, index, paths[2])
    require(0 < gas <= _number(fields[4]), 'gas used')
    logs = tuple(receipt_log(root, index, i, nodes) for i in range(len(result[3])))
    return Receipt(number, _number(header[11]), index, bytes.fromhex(digest), gas, gas * price, logs)


def _events(receipts):
    """Match accepted checkpoints to replayed blocks and emitted scores."""
    heights, epochs, days, observed = {}, [], [], []
    latest = None
    for receipt in receipts:
        for event in receipt.logs:
            if event.emitter == FRESH:
                require(len(event.topics) == 4 and event.topics[0] == OBSERVED and
                        event.topics[2:] == (latest, PRINCIPAL), 'observation topics')
                height = int.from_bytes(event.topics[1], 'big')
                require(heights.get(height) == latest and len(event.data) == 64,
                        'observation root or data')
                rating = int.from_bytes(event.data[:32], 'big', signed=True)
                require(event.data[32:] == (rating >= 31).to_bytes(32, 'big'), 'eligibility')
                observed.append((receipt.block_number, height, rating))
                continue
            require(event.emitter == STREAM and len(event.topics) == 3, 'feed event')
            kind, topic, root = event.topics
            index = int.from_bytes(topic, 'big')
            if kind == OPENED:
                days.append(index)
            elif kind == REPLAYED:
                require(index == 8 + len(heights), 'replay order')
                heights[index] = root
            else:
                require(kind == ACCEPTED and heights.get(index * 2 - 424) == root and
                        event.data == receipt.timestamp.to_bytes(32, 'big'), 'checkpoint event')
                epochs.append(index)
                latest = root
    require(days == [20787, 20788] and len(heights) == 47 and epochs == list(range(216, 236)),
            'feed history')
    require(observed == [(12_395_792, 12, 31), (12_395_810, 46, 36)], 'trial observations')
    return heights


def _observation_mask(height, root):
    # Ethereum execution-specs, forks/amsterdam/bloom.py. A log contributes
    # the emitter and topics only. Neither rating nor eligibility is indexed.
    mask = 0
    for part in (FRESH, OBSERVED, height.to_bytes(32, 'big'), root, PRINCIPAL):
        digest = keccak(part)
        for offset in (0, 2, 4):
            mask |= 1 << (int.from_bytes(digest[offset:offset + 2], 'big') & 2047)
    return mask


def _exclude_middle(history, root):
    # Even a single potential match (including a false positive) would
    # require further evidence. Inclusion always requires the receipt.
    mask = _observation_mask(36, root)
    for number in range(CALLS[0][0], CALLS[-1][0] + 1):
        header = history[number]
        require(int.from_bytes(header[6], 'big') & mask != mask, 'possible height 36 observation')


def _verify(block, proof):
    require(type(proof) is list and len(proof) == 2, 'witness shape')
    headers, paths = proof
    require(type(paths) is list and len(paths) == len(CALLS), 'call count')
    history = _headers(block, headers)
    receipts = tuple(_receipt(history[call[0]], call, path) for call, path in zip(CALLS, paths))
    heights = _events(receipts)
    _exclude_middle(history, heights[36])
    return receipts


def _load():
    path = Path(__file__).with_name('sepolia-receipts') / '12395785-12396413.rlp.gz'
    with gzip.open(path) as source:
        data = source.read(800_001)
    require(len(data) <= 800_000, 'oversized witness')
    return _rlp(data)


def verified():
    """Authenticate the public trial's historical receipts under the pinned checkpoint."""
    block = finalized_block()
    return block, _verify(block, _load())


if __name__ == '__main__':
    head, calls = verified()
    print(f'Sepolia block {head.block_number} confirms {len(calls)} trial transactions')
    for call in calls:
        print(call.block_number, call.transaction_index, '0x' + call.transaction_hash.hex(),
              call.gas_used, 'gas', call.fee_wei, 'wei')
    print(sum(c.gas_used for c in calls), 'gas', sum(c.fee_wei for c in calls), 'wei')
    print('No matching height 36 FreshNic observation from', CALLS[0][0], 'through', CALLS[-1][0])
