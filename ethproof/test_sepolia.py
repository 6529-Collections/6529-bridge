"""Public Sepolia replay. No node, credentials, transaction or test signer."""

from copy import deepcopy
import gzip
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from . import sepolia


class SepoliaReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proof = sepolia._load()

    def test_checkpoint_sources(self):
        # Capture evidence only. The verifier never loads these endpoint responses.
        path = Path(__file__).with_name('sepolia') / 'checkpoint-11858112.json.gz'
        with gzip.open(path) as source:
            capture = json.load(source)
        headers = capture['publicnode']
        self.assertTrue(headers['finalized'] and headers['data']['canonical'])
        self.assertFalse(headers['execution_optimistic'])
        self.assertEqual(headers['data']['root'], '0x' + sepolia.CHECKPOINT_ROOT.hex())
        self.assertEqual(headers['data']['header']['message'],
                         self.proof['bootstrap']['data']['header']['beacon'])
        by_slot = {int(x['slot']): x for x in capture['chainsafe']['data']['slots']}
        checkpoint = by_slot[sepolia.CHECKPOINT_SLOT]
        self.assertEqual(checkpoint['block_root'], headers['data']['root'])
        self.assertEqual(checkpoint['state_root'], headers['data']['header']['message']['state_root'])
        block = sepolia.finalized_block()
        self.assertEqual(by_slot[block.slot]['block_root'], '0x' + block.root.hex())
        genesis = capture['genesis']['data']
        self.assertEqual(int(genesis['genesis_time']), sepolia.GENESIS_TIME)
        self.assertEqual(genesis['genesis_validators_root'],
                         '0x' + sepolia.GENESIS_VALIDATORS_ROOT.hex())

    def test_finalized_execution(self):
        block = sepolia.finalized_block()
        self.assertEqual((block.slot, block.execution_slot, block.block_number, block.timestamp),
                         (11_858_144, 11_858_143, 12_396_413, 1_798_031_316))
        self.assertEqual(block.root.hex(),
                         '312ae1d7f3bbafa90e9dc882ff0c56da1da62f4a4d84e84ed0345c770669f33e')
        self.assertEqual(block.block_hash.hex(),
                         '6ea0c9110d7cac3445c8f829dce2942611380772d99d5c3a76940cdffb3a4728')
        self.assertEqual(block.state_root.hex(),
                         '5b0e51b1541e97d9cc0378b814753ee5cd623e65abd6972d96a52f679eaa8275')
        self.assertEqual(block.receipts_root.hex(),
                         '4dfa2a5a55872980d76b69ae780d408cec57de6938744b38ea4aa2749b73f91c')
        aggregate = self.proof['finality_update']['data']['sync_aggregate']
        self.assertEqual(int(aggregate['sync_committee_bits'], 16).bit_count(), 461)

    def test_trust_inputs_are_local(self):
        for field, value, reason in [
            ('CHECKPOINT_ROOT', bytes(32), 'untrusted bootstrap'),
            ('GENESIS_VALIDATORS_ROOT', bytes(32), 'invalid signature'),
            ('GLOAS_VERSION', bytes.fromhex('90000075'), 'invalid signature'),
            ('AS_OF_SLOT', 11_858_216, 'slot order'),
        ]:
            with self.subTest(field=field), patch.object(sepolia, field, value):
                with self.assertRaisesRegex(ValueError, reason):
                    sepolia._verify(self.proof)
        with self.assertRaisesRegex(ValueError, 'unexpected fields'):
            sepolia._verify(dict(self.proof, checkpoint='0x' + '00' * 32))

    def test_committee_and_branches(self):
        for path, reason in [
            (('bootstrap', 'header', 'beacon', 'parent_root'), 'untrusted bootstrap'),
            (('bootstrap', 'current_sync_committee', 'pubkeys', 5), 'bootstrap committee'),
            (('bootstrap', 'current_sync_committee_branch', 0), 'bootstrap committee'),
            (('finality_update', 'attested_header', 'beacon', 'parent_root'), 'invalid signature'),
            (('finality_update', 'finality_branch', 0), 'finality branch'),
            (('finality_update', 'finalized_header', 'execution_branch', 0), 'execution hash'),
            (('finality_update', 'finalized_header', 'execution_block_hash'), 'execution hash'),
        ]:
            proof = deepcopy(self.proof)
            sub = proof[path[0]]['data']
            for key in path[1:-1]:
                sub = sub[key]
            old = sub[path[-1]]
            sub[path[-1]] = old[:-1] + ('0' if old[-1] != '0' else '1')
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, reason):
                sepolia._verify(proof)

    def test_signed_quorum(self):
        for field, replacement, reason in [
            ('sync_committee_bits', '0x' + '00' * 64, 'insufficient participation'),
            ('sync_committee_bits', '0x' + 'ff' * 64, 'invalid signature'),
            ('sync_committee_signature', '0xc0' + '00' * 95, 'invalid aggregate'),
        ]:
            proof = deepcopy(self.proof)
            proof['finality_update']['data']['sync_aggregate'][field] = replacement
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, reason):
                sepolia._verify(proof)

    def test_finality_and_window(self):
        for field, value, reason in [
            ('signature_slot', '11858218', 'slot order'),
            ('signature_slot', '11858216', 'slot order'),
            ('finalized_header', self.proof['bootstrap']['data']['header'], 'slot order'),
            ('finalized_header', self.proof['finality_update']['data']['attested_header'],
             'finality branch'),
            ('finality_branch', [], 'SSZ branch length'),
        ]:
            proof = deepcopy(self.proof)
            proof['finality_update']['data'][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, reason):
                sepolia._verify(proof)
        proof = deepcopy(self.proof)
        proof['bootstrap']['version'] = 'fulu'
        with self.assertRaisesRegex(ValueError, 'unexpected fork'):
            sepolia._verify(proof)

    def test_amsterdam_header_commitment(self):
        for field in ('stateRoot', 'receiptsRoot', 'blockAccessListHash', 'parentBeaconBlockRoot',
                      'slotNumber', 'number', 'timestamp'):
            proof = deepcopy(self.proof)
            is_hash = field.endswith(('Root', 'Hash'))
            proof['execution_header'][field] = '0x' + '00' * 32 if is_hash else '0x1'
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'Amsterdam header'):
                sepolia._verify(proof)
        proof = deepcopy(self.proof)
        proof['execution_header']['number'] = '0x0bd277d'
        with self.assertRaisesRegex(ValueError, 'noncanonical quantity'):
            sepolia._verify(proof)


if __name__ == '__main__':
    unittest.main()
