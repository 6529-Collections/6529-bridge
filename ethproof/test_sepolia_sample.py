"""Later chain membership and observation-time separation for the public sample."""

from copy import deepcopy
import unittest

from . import sepolia_sample as sample


class SampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.update, cls.extension = sample._load()
        cls.previous = sample.receipts._load()[0]
        cls.head, cls.history = sample._history(cls.update, cls.extension, cls.previous)
        cls.included = sample._rows('included.jsonl')
        cls.confirmed = sample._rows('confirmed.jsonl')

    def test_finalized_extension(self):
        checked = sample.verified()
        self.assertEqual((len(self.extension), len(self.previous), len(self.history)),
                         (155, 629, 784))
        self.assertEqual((checked.head.slot, checked.head.execution_slot, checked.head.timestamp),
                         (11_858_304, 11_858_303, 1_798_033_236))
        self.assertEqual(checked.head.block_hash.hex(),
                         '402a1eb89c06a175819c80e63a9fdc49e7057f581e0b41f07cb97350e1aea2c5')
        self.assertEqual((len(checked.included), checked.included[0], checked.included[-1]),
                         (120, 12_395_997, 12_396_540))
        self.assertEqual((len(checked.confirming), checked.confirming[0], checked.confirming[-1]),
                         (20, 12_396_013, 12_396_568))
        self.assertIn(12_396_413, checked.confirming)

    def test_reject_bad_update(self):
        update = deepcopy(self.update)
        update['data']['sync_aggregate']['sync_committee_bits'] = '0x' + 'ff' * 64
        with self.assertRaisesRegex(ValueError, 'invalid signature'):
            sample._history(update, self.extension, self.previous)

    def test_missing_or_changed_parent(self):
        for index in [0, 70, -1]:
            extension = self.extension.copy()
            extension[index] += b'\0'
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, 'hash'):
                sample._history(self.update, extension, self.previous)
        with self.assertRaisesRegex(ValueError, 'extension length'):
            sample._history(self.update, self.extension[:-1], self.previous)
        with self.assertRaisesRegex(ValueError, 'previous head'):
            sample._history(self.update, self.extension, self.previous[1:])

    def test_each_record_must_match(self):
        for name, field in [('included', 'block'), ('confirmed', 'block'),
                            ('confirmed', 'finalBlock')]:
            for key, replacement in [('hash', '0x' + '00' * 32), ('time', 0), ('n', 1)]:
                included, confirmed = deepcopy(self.included), deepcopy(self.confirmed)
                rows = included if name == 'included' else confirmed
                rows[-1][field][key] = replacement
                with self.subTest(source=name, field=field, key=key):
                    with self.assertRaisesRegex(ValueError, 'sample block mismatch'):
                        sample._check(self.head, self.history, included, confirmed)

    def test_canonical_substitution_or_missing_row(self):
        rows = deepcopy(self.confirmed)
        rows[0]['finalBlock'] = rows[10]['finalBlock']
        with self.assertRaisesRegex(ValueError, 'unexpected sample selection'):
            sample._check(self.head, self.history, self.included, rows)
        with self.assertRaisesRegex(ValueError, 'row count'):
            sample._check(self.head, self.history, self.included[:-1], self.confirmed)

    def test_proof_ignores_observer_metadata(self):
        included = [{'block': row['block']} for row in self.included]
        confirmed = [{'block': row['block'], 'finalBlock': row['finalBlock']}
                     for row in self.confirmed]
        self.assertEqual(sample._check(self.head, self.history, included, confirmed),
                         sample._check(self.head, self.history, self.included, self.confirmed))


if __name__ == '__main__':
    unittest.main()
