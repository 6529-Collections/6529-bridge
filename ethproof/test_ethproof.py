"""Offline positive, malformed-witness and substitution tests."""

import json
import unittest
from copy import deepcopy
from dataclasses import replace

from eth_hash.auto import keccak

from . import Log, TEST_ANCHOR, TEST_SLOT, verify
from .beacon import END_EPOCH, MAX_AGE_EPOCHS, ZERO
from .fixtures import START, make_chain, make_proof


def _word(n):
    return n.to_bytes(32, 'big')


LOCK = Log(bytes.fromhex('6a' * 20), (
    keccak(b'Locked(bytes32,uint64,bytes32,uint256,uint256)'),
    _word(6529), _word(1), _word(22)), _word(19) + _word(1))
ACK = Log(bytes.fromhex('6b' * 20), (
    keccak(b'CheckpointAccepted(bytes32,uint64,bytes32,bytes32,bytes32)'),
    _word(6529), _word(3), _word(31)), _word(32) + _word(33))


def verify_test(proof):
    return verify(proof, TEST_ANCHOR, TEST_SLOT)


class EventProofTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proof = make_proof([LOCK, ACK])

    def test_bytes_to_log(self):
        p = json.dumps(self.proof).encode()
        log = verify_test(p)
        self.assertEqual((log.emitter, log.topics, log.data), (LOCK.emitter, LOCK.topics, LOCK.data))
        self.assertEqual((log.receipt_index, log.log_index, log.block_number), (1, 0, 101))
        second = verify_test(dict(self.proof, log_index=1))
        self.assertEqual(second.emitter, ACK.emitter)
        self.assertEqual(second.topics, ACK.topics)
        self.assertEqual(second.block_hash, log.block_hash)

    def test_anchor_and_genesis(self):
        for field in ['root', 'genesis_validators_root']:
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(self.proof, replace(TEST_ANCHOR, **{field: ZERO}), TEST_SLOT)
        with self.assertRaises(ValueError):
            verify_test(dict(self.proof, root='0x' + TEST_ANCHOR.root.hex()))

    def test_time_and_forks(self):
        edge = START + 32 * MAX_AGE_EPOCHS + 31
        self.assertEqual(verify(self.proof, TEST_ANCHOR, edge).emitter, LOCK.emitter)
        for clock in (START + 96, START + 32 * (MAX_AGE_EPOCHS + 1), END_EPOCH * 32, True):
            with self.subTest(clock=clock), self.assertRaises(ValueError):
                verify(self.proof, TEST_ANCHOR, clock)

    def test_quorum_boundary(self):
        with self.assertRaisesRegex(ValueError, "insufficient participation"):
            verify_test(make_proof([LOCK], participants=341))
        for n in [342, 512]:
            self.assertEqual(verify_test(make_proof([LOCK], participants=n)).topics, LOCK.topics)

    def test_invalid_aggregate(self):
        for field, replacement in [
            ('sync_committee_signature', '0xc0' + '00' * 95),
            ('sync_committee_bits', '0x' + 'ff' * 64),
            ('sync_committee_bits', '0x' + 'ff' * 63),
            ('sync_committee_signature', '0x' + '00' * 96),
        ]:
            p = deepcopy(self.proof)
            p['updates'][0]['sync_aggregate'][field] = replacement
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_test(p)

    def test_finality_required(self):
        p = deepcopy(self.proof)
        p['updates'][0].pop('finalized_header')
        with self.assertRaises(ValueError):
            verify_test(p)
        with self.assertRaises(ValueError):
            verify_test(dict(self.proof, updates=[]))
        p = deepcopy(self.proof)
        p['updates'][0]['signature_slot'] = str(START + 8192)
        with self.assertRaisesRegex(ValueError, "missing committee"):
            verify(p, TEST_ANCHOR, START + 8193)

    def test_no_optimistic_substitution(self):
        p = deepcopy(self.proof)
        update = p['updates'][0]
        update['finalized_header'] = update['attested_header']
        with self.assertRaisesRegex(ValueError, "finality branch"):
            verify_test(p)
        p = deepcopy(self.proof)
        p['updates'][0]['finality_branch'].append('0x' + '00' * 32)
        with self.assertRaisesRegex(ValueError, "SSZ branch length"):
            verify_test(p)

    def test_authentication_chain(self):
        paths = [
            ('bootstrap', 'current_sync_committee_branch', 0),
            ('bootstrap', 'current_sync_committee', 'pubkeys', 507),
            ('bootstrap', 'header', 'beacon', 'state_root'),
            ('updates', 0, 'finality_branch', 3),
            ('updates', 0, 'attested_header', 'beacon', 'parent_root'),
            ('updates', 0, 'finalized_header', 'execution_branch', 2),
            ('updates', 0, 'finalized_header', 'execution', 'block_hash'),
            ('updates', 0, 'finalized_header', 'execution', 'receipts_root'),
            ('nodes', 0), ('nodes', 1),
        ]
        for path in paths:
            p = deepcopy(self.proof)
            sub = p
            for key in path[:-1]:
                sub = sub[key]
            value = sub[path[-1]]
            sub[path[-1]] = value[:-1] + ('1' if value[-1] == '0' else '0')
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify_test(p)

    def test_ancestors(self):
        proofs = make_chain([[LOCK], [ACK], [ACK, LOCK]])
        first, second, last = [verify_test(batch[0]) for batch in proofs]
        self.assertLess(first.slot, first.finalized_slot)
        self.assertEqual(first.finalized_root, last.finalized_root)
        self.assertEqual(first.block_hash, second.parent_hash)
        self.assertEqual(first.block_hash, verify_test(make_proof([LOCK])).block_hash)
        damaged = deepcopy(proofs[0][0])
        damaged['ancestors'].pop(0)
        with self.assertRaisesRegex(ValueError, "ancestry"):
            verify_test(damaged)
        unrelated = make_chain([[ACK], [ACK]])[0][0]
        with self.assertRaises(ValueError):
            verify_test(dict(proofs[0][0], nodes=unrelated['nodes']))

    def test_path_and_log_selection(self):
        for key, bad in [('receipt_index', 0), ('log_index', 2), ('log_index', -1),
                         ('receipt_index', True), ('nodes', self.proof['nodes'][:1]),
                         ('nodes', self.proof['nodes'] + [self.proof['nodes'][0]])]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_test(dict(self.proof, **{key: bad}))

    def test_status_and_envelope(self):
        with self.assertRaisesRegex(ValueError, "failed"):
            verify_test(make_proof([LOCK], success=False))
        with self.assertRaisesRegex(ValueError, "unknown receipt type"):
            verify_test(make_proof([LOCK], kind=5))
        for kind in range(5):
            self.assertEqual(verify_test(make_proof([LOCK], kind=kind)).data, LOCK.data)

    def test_strict_shapes(self):
        for witness in (b'{"updates":[],"updates":[]}', b'[]', b'x' * 2_000_001,
                        dict(self.proof, nodes=['0x00']), dict(self.proof, updates=[{}])):
            with self.assertRaises(ValueError):
                verify_test(witness)
        for bad in [replace(LOCK, emitter=b''), replace(LOCK, topics=(b'1',)),
                    replace(LOCK, topics=(_word(1),) * 5)]:
            with self.assertRaisesRegex(ValueError, "log fields"):
                verify_test(make_proof([bad]))


if __name__ == '__main__':
    unittest.main()
