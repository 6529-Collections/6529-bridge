"""Generate public dummy data. No chain, account, node, or live signer is involved."""

from copy import deepcopy
from functools import lru_cache

import rlp
from eth_hash.auto import keccak

from . import TEST_ANCHOR, Log
from .beacon import G1, ZERO, branch, committee, digest, execution_root, header, signed_message

ORDER = 0x73EDA753299D7D483339D80809A1D80553BDA402FFFE5BFEFFFFFFFF00000001
START = 15_409_152
SCALARS = tuple(int.from_bytes(digest(b'6529/fixture/key/' + i.to_bytes(2, 'big')), 'big')
                % (ORDER - 1) + 1 for i in range(512))


def _hex(blob):
    return '0x' + blob.hex()


def _siblings(gindex):
    return [_hex(digest(bytes([gindex, i]))) for i in range(gindex.bit_length() - 1)]


def _bloom(logs):
    mask = 0
    for log in logs:
        for item in [log.emitter, *log.topics]:
            h = keccak(item)
            for i in range(0, 6, 2):
                mask |= 1 << (int.from_bytes(h[i:i + 2], 'big') & 2047)
    return mask.to_bytes(256, 'big')


def _trie(logs, kind=2, success=True):
    """Two receipts at keys RLP(0) = 0x80 and RLP(1) = 0x01."""
    dummy = b'\x02' + rlp.encode([1, 21000, bytes(256), []])
    data = [[log.emitter, list(log.topics), log.data] for log in logs]
    value = (bytes([kind]) if kind else b'') + rlp.encode([int(success), 160000, _bloom(logs), data])
    children = [b''] * 17
    children[8] = keccak(rlp.encode([b'\x30', dummy]))
    leaf = rlp.encode([b'\x31', value])
    children[0] = keccak(leaf)
    root_node = rlp.encode(children)
    return keccak(root_node), [_hex(root_node), _hex(leaf)]


def _block(slot, number, parent, receipts=ZERO, state=ZERO, bloom=bytes(256)):
    parent_root, prev_hash = (parent.root, parent.block_hash) if parent else (ZERO, ZERO)
    # The block hash stands in for a full EL header. Only SSZ light-client
    # verification, not execution of transactions, is under test.
    block_hash = keccak(prev_hash + receipts + number.to_bytes(8, 'big') + slot.to_bytes(8, 'big'))
    execution = {
        'parent_hash': _hex(prev_hash), 'fee_recipient': _hex(bytes(20)),
        'state_root': _hex(ZERO), 'receipts_root': _hex(receipts), 'logs_bloom': _hex(bloom),
        'prev_randao': _hex(ZERO), 'block_number': str(number), 'gas_limit': '30000000',
        'gas_used': '160000', 'timestamp': str(1606824023 + 12 * slot),
        'extra_data': '0x', 'base_fee_per_gas': '1000000000', 'block_hash': _hex(block_hash),
        'transactions_root': _hex(ZERO), 'withdrawals_root': _hex(ZERO),
        'blob_gas_used': '0', 'excess_blob_gas': '0',
    }
    siblings = _siblings(25)
    body = branch(execution_root(execution), siblings, 25)
    beacon = {'slot': str(slot), 'proposer_index': '7', 'parent_root': _hex(parent_root),
              'state_root': _hex(state), 'body_root': _hex(body)}
    return {'beacon': beacon, 'execution': execution, 'execution_branch': siblings}


@lru_cache(maxsize=1)
def _bootstrap():
    current = {'pubkeys': [_hex(G1.scalar_mul(n).compress()) for n in SCALARS],
               'aggregate_pubkey': _hex(G1.scalar_mul(sum(SCALARS) % ORDER).compress())}
    siblings = _siblings(86)
    state = branch(committee(current)[1], siblings, 86)
    return {'header': _block(START, 100, None, state=state),
            'current_sync_committee': current, 'current_sync_committee_branch': siblings}


def _update(final, participants):
    last = header(final)
    siblings = _siblings(169)
    state = branch(last.root, siblings, 169)
    attested = _block(last.slot + 64, last.block_number + 1, last, state=state)
    message = signed_message(header(attested), TEST_ANCHOR.genesis_validators_root)
    # All dummy secret scalars are public. Same-message BLS aggregation is
    # linear, so compute the aggregate signature with one multiplication.
    signature = message.scalar_mul(sum(SCALARS[:participants]) % ORDER).compress()
    bitmap = ((1 << participants) - 1).to_bytes(64, 'little')
    aggregate = {'sync_committee_bits': _hex(bitmap), 'sync_committee_signature': _hex(signature)}
    return {'attested_header': attested, 'finalized_header': final, 'finality_branch': siblings,
            'sync_aggregate': aggregate, 'signature_slot': str(last.slot + 65)}


def _witness(blocks, first_number, participants, kind, success):
    if not (1 <= len(blocks) <= 32 and 0 <= participants <= 512):
        raise ValueError("bad fixture dimensions")
    bootstrap = _bootstrap()
    parent = header(bootstrap['header'])
    chain, paths = [], []
    for i, logs in enumerate(blocks):
        receipts, nodes = _trie(logs, kind, success)
        current = _block(START + 32 * (i + 1), first_number + i, parent,
                         receipts=receipts, bloom=_bloom(logs))
        chain.append(current)
        paths.append(nodes)
        parent = header(current)
    update = _update(chain[-1], participants)
    return [{'bootstrap': bootstrap, 'updates': [update], 'ancestors': chain[i:-1][::-1],
             'receipt_index': 1, 'log_index': 0, 'nodes': nodes} for i, nodes in enumerate(paths)]


def make_chain(blocks: list[list[Log]]) -> list[list[dict]]:
    """One witness per log. Every block opens under the same finality update."""
    frames = _witness(blocks, 101, 342, 2, True)
    return [[deepcopy(dict(frame, log_index=j)) for j in range(len(logs))]
            for frame, logs in zip(frames, blocks)]


def make_proof(logs: list[Log], log_index=0, block_number=101, *,
               participants=342, kind=2, success=True):
    proof = _witness([logs], block_number, participants, kind, success)[0]
    return deepcopy(dict(proof, log_index=log_index))
