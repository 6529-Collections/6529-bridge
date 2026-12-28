"""Historical period 1448 replay and two-contract storage comparison."""

from copy import deepcopy
from dataclasses import replace
import unittest

from reader.codec import num

from . import sepolia_rotation as rotation, sepolia_second as second, sepolia_status as pilot
from .beacon import PERIOD


class SecondRotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.update, cls.header, cls.paths = second._load()
        cls.result = second.verified()
        cls.previous = pilot.verified()
        cls.prior, _ = rotation.replay()

    def test_period_1448_uses_previously_verified_committee(self):
        result = self.result
        self.assertEqual(self.prior.period, 1447)
        self.assertIsNotNone(self.prior.next_keys)
        state = rotation.advance(self.prior, self.update, current_slot=second.AS_OF_SLOT)
        self.assertEqual(state.current_keys, self.prior.next_keys)
        self.assertEqual(state.period, 1448)
        self.assertIsNone(state.next_keys)
        self.assertTrue(all(slot // PERIOD == 1448
                            for slot in (result.head.slot, result.attested, result.signature)))
        self.assertEqual((result.head.slot, result.attested, result.signature,
                          result.participants), (11_862_016, 11_862_100, 11_862_101, 479))
        self.assertEqual(result.head.root.hex(), "23978475fc67e5d89d479366fc350dbd4bbb268ba268b35bf3d5a41bd19803d5")

    def test_historical_record_at_second_snapshot(self):
        result = self.result
        self.assertEqual((result.head.execution_slot, result.head.block_number,
                          result.head.timestamp), (11_862_015, 12_400_025, 1_798_077_780))
        self.assertEqual(result.head.block_hash.hex(), "44b9c5a7e6b5708c1334ad79581e433a4fff715656c601c2fd2d0f02bf533a08")
        self.assertEqual(result.head.state_root.hex(), "3ec8c1b6872ef261f35d7e9ad1b6db111d7d25cd93756407efd9cb5f6d06df69")
        self.assertEqual(result.digest, self.previous.digest)
        self.assertEqual(result.head.timestamp - self.previous.head.timestamp, 8 * 3600)
        self.assertEqual(result.source_words, self.previous.source_words)
        self.assertEqual(len(result.source_words), 9)
        self.assertEqual(num(result.source_words[3][:8]), 1_793_011_200_000)
        self.assertEqual(num(result.source_words[3][8:16]), 1855)
        self.assertEqual(result.digest.hex(), "0830b615d64bc859cf4bc45f29e102c61fd64c264247942cf30fa58ab7820532")

    def test_missing_rotation_and_early_clock(self):
        with self.assertRaisesRegex(ValueError, "missing committee transition"):
            rotation.advance(replace(self.prior, next_keys=None), self.update,
                             current_slot=second.AS_OF_SLOT)
        with self.assertRaisesRegex(ValueError, "slot order"):
            rotation.advance(self.prior, self.update, current_slot=self.result.signature - 1)
        state = rotation.advance(self.prior, self.update, current_slot=second.AS_OF_SLOT)
        with self.assertRaisesRegex(ValueError, "no progress"):
            rotation.advance(state, self.update, current_slot=second.AS_OF_SLOT)

    def test_prior_period_cannot_substitute_for_the_new_update(self):
        old_update, _, old_paths = pilot._load()
        with self.assertRaisesRegex(ValueError, "expected period 1448"):
            second._verify(old_update, self.header, old_paths[12:])

    def test_reject_altered_finality_or_execution(self):
        update = deepcopy(self.update)
        update["data"]["sync_aggregate"]["sync_committee_bits"] = "0x" + "00" * 64
        with self.assertRaisesRegex(ValueError, "insufficient participation"):
            second._verify(update, self.header, self.paths)
        update = deepcopy(self.update)
        update["data"]["finality_branch"][0] = "0x" + "00" * 32
        with self.assertRaisesRegex(ValueError, "finality branch"):
            second._verify(update, self.header, self.paths)
        with self.assertRaisesRegex(ValueError, "Amsterdam header hash"):
            second._verify(self.update, dict(self.header, stateRoot="0x" + "00" * 32), self.paths)

    def test_reject_missing_or_misplaced_paths(self):
        head = self.result.head
        with self.assertRaisesRegex(ValueError, "path count"):
            second._compare(head, self.paths[:-1], self.previous)
        for index in range(12):
            changed = list(self.paths)
            changed[index] = self.paths[(index + 1) % 12]
            with self.subTest(index=index), self.assertRaises(ValueError):
                second._compare(head, changed, self.previous)
        with self.assertRaises(ValueError):
            second._compare(head, pilot._load()[2][12:], self.previous)

    def test_reject_wrong_runtime_and_different_values(self):
        head = self.result.head
        with self.assertRaisesRegex(ValueError, "account code hash"):
            pilot._storage(head.state_root, pilot.APP, pilot.SOURCE_CODE, [0], self.paths[10:])
        with self.assertRaisesRegex(ValueError, "account code hash"):
            pilot._storage(head.state_root, pilot.SOURCE, pilot.APP_CODE, range(22, 31), self.paths[:10])
        for changed in (replace(self.previous, digest=bytes(32)),
                        replace(self.previous, source_words=self.previous.source_words[::-1])):
            with self.assertRaisesRegex(ValueError, "different stored observation"):
                second._compare(head, self.paths, changed)
        with self.assertRaisesRegex(ValueError, "not a later snapshot"):
            second._compare(self.previous.head, self.paths, self.previous)
