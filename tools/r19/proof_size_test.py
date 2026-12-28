from unittest import TestCase

from .proof_size import EXECUTION_CAP, amsterdam_floor, floor, sizes


class PayloadTest(TestCase):
    def test_amsterdam_call_floor(self):
        self.assertEqual(amsterdam_floor(0), 15000)
        self.assertEqual(amsterdam_floor(19940), 1291160)
        self.assertLessEqual(amsterdam_floor(261909), EXECUTION_CAP)
        self.assertGreater(amsterdam_floor(261910), EXECUTION_CAP)
        for value in (True, -1, 1.5):
            with self.assertRaises(ValueError):
                amsterdam_floor(value)

    def test_calldata_floor_counts_zero_bytes(self):
        self.assertEqual(floor(b""), 21000)
        self.assertEqual(floor(bytes([0, 255, 0, 1])), 21100)
        self.assertEqual(floor(b"\x00" * 32), 21320)
        self.assertEqual(floor(b"\x01" * 32), 22280)

    def test_claims_count_only_once(self):
        row = (bytes(40), bytes(40), bytes(2264))
        self.assertEqual(sizes(iter([row, row]), b"\xff"),
                         dict(raw_bytes=4528, raw_floor=66280, proof_bytes=1,
                              proof_floor=21040, claim_bytes=160, with_claims_floor=22640))
        for items in ([], [(b"a", row[1], row[2])], [(row[0], row[1], row[2][1:])]):
            with self.assertRaises(ValueError):
                sizes(items, b"\xff")
        with self.assertRaises(ValueError):
            sizes([row], b"")
