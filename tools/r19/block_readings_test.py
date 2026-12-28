"""Read actual local Validator records and preserve the independently captured first root."""

from unittest import TestCase

from .block_readings import inputs, nic_at, wallet_at
from .validator_window import duty, linked
from .window_cost import Job, pending

TDH_PIN = bytes.fromhex("31d48f790060949016887a7e254845a2d00d3a5c9872b158d56ea973f39b6b0c")
NATIVE_PIN = bytes.fromhex("5b893d58f73593c272a825d03057271ca5447efb8c3fe6d06ba88dd38bb42fbe")
NIC_PIN = bytes.fromhex("6a6d419ec796a6b21503c85fa5f90597dca71458559a54233aba4079ca997007")
NIC_NATIVE_PIN = bytes.fromhex("f264fef2dbfaf0c230acff89b680d1d0ae2470e4d77f9a77623a5ec80cf91c2c")


class LocalStanding(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.start, cls.rows = inputs("tdh", TDH_PIN)

    def test_tdh_changes_follow_native_applied_days(self):
        self.assertEqual(self.start[2], 86)
        self.assertEqual([r[0].epoch for r in self.rows], list(range(94, 151, 8)))
        self.assertEqual([r[0].rule for r in self.rows], [3, 3, 4, 4, 4, 4, 4, 5])
        changes = {}
        for _, _, _, (day, wallet, identity, basis, weight) in self.rows:
            self.assertEqual(wallet, identity)
            self.assertLessEqual(basis, day)
            self.assertGreater(weight, 0)
            self.assertEqual(changes.setdefault(day, wallet), wallet)
        self.assertEqual(changes, {20748: 27272, 20749: 27919, 20750: 28746})

    def test_each_intermediate_proof_binds_the_whole_history(self):
        block, frame, reading, _ = self.rows[0]
        previous = self.start[1]
        for i in range(4):
            links = list(frame[4])
            links[i] = self.rows[1][1][4][i]
            with self.assertRaisesRegex(ValueError, "wrong intermediate block"):
                linked(previous, block, links)
        with self.assertRaisesRegex(ValueError, "disconnected history"):
            linked(block.root, block, frame[4])
        with self.assertRaisesRegex(ValueError, "missing finality proof"):
            linked(previous, block, frame[4][1:])
        with self.assertRaisesRegex(ValueError, "wrong epoch"):
            duty(self.start, previous, 1, frame[0])
        with self.assertRaises(ValueError):
            wallet_at(self.rows[1][0], reading)

    def test_opening_and_anchor_are_independent_inputs(self):
        with self.assertRaisesRegex(ValueError, "unexpected history"):
            inputs("tdh", self.start[1])
        block, _, reading, _ = self.rows[0]
        with self.assertRaisesRegex(ValueError, "wrong wallet opening"):
            wallet_at(block, (*reading[:2], self.rows[-1][2][2]))

    def test_same_wallet_next_signing_session(self):
        start, later = inputs("tdh-native", NATIVE_PIN)
        self.assertEqual(start[0], self.start[0])
        self.assertEqual(start[5], self.start[5])
        self.assertFalse(set(start[6]) & set(self.start[6]))
        self.assertEqual(later[0][2][0], self.rows[-1][2][0])
        self.assertEqual(later[0][3], self.rows[-1][3])
        self.assertEqual([r[3][1] for r in later], [28746] * 2 + [29581] * 5 + [30411])
        self.assertEqual([r[0].rule for r in later], [5, 5, 6, 6, 6, 6, 7, 7])

    def test_restart_uses_only_an_accepted_root(self):
        initial = self.start[1].hex()
        jobs = [Job(b.epoch, "", "", "", b.root.hex(), "tdh", value[1]) for b, _, _, value in self.rows]
        self.assertEqual(pending(jobs, initial, initial), jobs[0])
        for i in range(7):
            self.assertEqual(pending(jobs, jobs[i].result, initial), jobs[i + 1])
        self.assertIsNone(pending(jobs, jobs[-1].result, initial))
        with self.assertRaisesRegex(ValueError, "unrecognized"):
            pending(jobs, "00" * 32, initial)


class PairedNic(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.anchor, cls.slow = inputs("nic", NIC_PIN)
        cls.other, cls.fast = inputs("nic-native", NIC_NATIVE_PIN)

    def test_same_blocks_and_readings_with_separate_signers(self):
        self.assertEqual(self.anchor[:6], self.other[:6])
        self.assertEqual(self.anchor[2], 186)
        self.assertFalse(set(self.anchor[6]) & set(self.other[6]))
        for left, right in zip(self.slow, self.fast, strict=True):
            self.assertEqual(left[0], right[0])
            self.assertEqual(left[1][:-1], right[1][:-1])
            self.assertNotEqual(left[1][-1], right[1][-1])
            self.assertEqual(left[2:], right[2:])
        with self.assertRaisesRegex(ValueError, "unexpected history"):
            inputs("nic", NIC_NATIVE_PIN)

    def test_one_rater_changed_one_principal_twice(self):
        self.assertEqual([r[0].epoch for r in self.fast], list(range(194, 251, 8)))
        self.assertEqual([r[0].rule for r in self.fast], [6] * 3 + [7] * 5)
        subject = self.fast[0][3][0]
        self.assertTrue(any(subject))
        expected = [31] * 5 + [27] + [36] * 2
        self.assertEqual([r[3] for r in self.fast], [(subject, score, 1) for score in expected])
        for old, current in zip(self.fast, self.fast[1:]):
            with self.assertRaises(ValueError):
                nic_at(current[0], old[2])
