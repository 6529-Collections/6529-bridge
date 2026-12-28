"""Public Sepolia trial. Historical evidence only, with no network access."""

from copy import deepcopy
from dataclasses import replace
import unittest

from . import sepolia_receipts as trial
from . import sepolia_storage


class RecoveryReceiptsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.block, cls.calls = trial.verified()
        cls.proof = trial._load()

    def test_transaction_receipt_pairs_and_costs(self):
        self.assertEqual(self.block.block_number, 12_396_413)
        self.assertEqual(len(self.calls), 16)
        self.assertEqual(len({c.transaction_hash for c in self.calls}), 16)
        self.assertEqual(sum(c.gas_used for c in self.calls), 138_226_338)
        self.assertEqual(sum(c.fee_wei for c in self.calls), 74_412_545_583_186)
        self.assertEqual(sum(c.gas_used for c in self.calls[:2]), 47_034_428)
        self.assertEqual(sum(len(c.logs) for c in self.calls), 71)
        first, last = self.calls[6], self.calls[-1]
        self.assertEqual((first.transaction_index, first.gas_used, first.fee_wei),
                         (0, 333_846, 166_933_683_072))
        self.assertEqual((last.transaction_index, last.gas_used, last.fee_wei),
                         (94, 205_720, 164_584_640_240))

    def test_observed_logs_against_independent_storage_openings(self):
        block, readings = sepolia_storage.verified()
        self.assertEqual(block, self.block)
        accepted = {log.topics[2]: call.timestamp for call in self.calls for log in call.logs
                    if log.topics[0] == trial.ACCEPTED}
        self.assertEqual([accepted[r.root] for r in readings], [r.accepted for r in readings])
        self.assertEqual([r.accepted - r.scheduled for r in readings], [100, 184, 152])
        self.assertEqual([r.rating for r in readings], [31, 27, 36])
        # The middle checkpoint arrived late. Only two of these sixteen
        # transactions published a score. The third source reading was 36.
        observations = [(c, log) for c in self.calls for log in c.logs if log.emitter == trial.FRESH]
        self.assertEqual(len(observations), 2)
        for (call, log), row, age in zip(observations, [readings[0], readings[2]], [112, 164]):
            self.assertEqual(call.logs, (log,))
            self.assertEqual(log.topics, (trial.OBSERVED, row.height.to_bytes(32, 'big'),
                                          row.root, row.principal))
            self.assertEqual(log.data, row.rating.to_bytes(32, 'big', signed=True)
                             + (1).to_bytes(32, 'big'))
            self.assertEqual(call.timestamp - row.scheduled, age)
            self.assertGreater(self.block.timestamp - row.scheduled, sepolia_storage.MAX_AGE)

    def test_bloom_exclusion_and_positive_controls(self):
        history = trial._headers(self.block, self.proof[0])
        self.assertEqual(len(history), 629)
        _, rows = sepolia_storage.verified()
        for row, number in zip((rows[0], rows[2]), (12_395_792, 12_395_810)):
            mask = trial._observation_mask(row.height, row.root)
            self.assertEqual(int.from_bytes(history[number][6], 'big') & mask, mask)
        middle = rows[1]
        self.assertEqual(middle.height, 36)
        self.assertEqual(trial._events(self.calls)[36], middle.root)
        trial._exclude_middle(history, middle.root)
        history[12_395_806][6] = trial._observation_mask(36, middle.root).to_bytes(256, 'big')
        with self.assertRaisesRegex(ValueError, 'possible height 36 observation'):
            trial._exclude_middle(history, middle.root)

    def test_parent_chain_and_call_count(self):
        for index in (0, 321, -1):
            proof = deepcopy(self.proof)
            proof[0][index] += b'\0'
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, 'parent hash'):
                trial._verify(self.block, proof)
        headers, paths = self.proof
        with self.assertRaisesRegex(ValueError, 'header count'):
            trial._verify(self.block, [headers[1:], paths])
        with self.assertRaisesRegex(ValueError, 'call count'):
            trial._verify(self.block, [headers, paths[:-1]])

    def test_same_index_and_digest(self):
        headers, paths = self.proof
        number, index, digest = trial.CALLS[-1]
        header = trial._headers(self.block, headers)[number]
        with self.assertRaisesRegex(ValueError, 'transaction hash'):
            trial._receipt(header, (number, index, '00' * 32), paths[-1])
        with self.assertRaisesRegex(ValueError, 'MPT'):
            trial._receipt(header, (number, index - 1, digest), paths[-1])
        tx, current, previous = paths[-1]
        with self.assertRaisesRegex(ValueError, 'MPT'):
            trial._receipt(header, trial.CALLS[-1], [tx, previous, current])

    def test_modified_transaction_receipt_or_previous_receipt(self):
        for path in range(3):
            proof = deepcopy(self.proof)
            proof[1][-1][path][-1] += b'\0'
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'MPT node hash'):
                trial._verify(self.block, proof)
        proof = deepcopy(self.proof)
        proof[1][6][2] = proof[1][5][2]
        with self.assertRaisesRegex(ValueError, 'unexpected previous receipt'):
            trial._verify(self.block, proof)

    def test_wrong_emitter_root_principal_or_rating(self):
        last = self.calls[-1]
        event, = last.logs
        for change in (dict(emitter=trial.STREAM),
                       dict(topics=event.topics[:2] + (bytes(32), trial.PRINCIPAL)),
                       dict(topics=event.topics[:3] + (bytes(32),)),
                       dict(data=(27).to_bytes(32, 'big') + bytes(32))):
            bad = replace(last, logs=(replace(event, **change),))
            with self.subTest(change=change), self.assertRaises(ValueError):
                trial._events(self.calls[:-1] + (bad,))


if __name__ == '__main__':
    unittest.main()
