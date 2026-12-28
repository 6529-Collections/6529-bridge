"""Check the offline inputs independently of a validator checkout."""

import json
import unittest

from .model import Mirror, TRACE, examples


class MirrorTest(unittest.TestCase):
    def test_wire_vectors(self):
        unique, pooled = examples()
        self.assertEqual([unique, pooled], json.loads(TRACE.read_text()))
        self.assertNotEqual(unique["asset"], pooled["asset"])
        self.assertEqual(unique["remaining"], {"6": 0, "8": 0})
        self.assertEqual(pooled["remaining"], {"6": 1, "8": 0})
        for row in (unique, pooled):
            burned = 0
            for seq, event in enumerate(row["burns"], 1):
                self.assertEqual(int(event["topics"][1], 16), seq)
                data = bytes.fromhex(event["data"])
                self.assertEqual(len(data), 160)
                self.assertEqual(data[:32].hex(), row["asset"])
                burned += int.from_bytes(data[32:64], "big")
            self.assertEqual(sum(row["remaining"].values()) + burned, row["quantity"])

    def test_spend_only_owned_quantity(self):
        mirror = Mirror(0, 4)
        mirror.transfer(6, 8, 3)
        for amount in (-1, 0, 2):
            with self.assertRaises(ValueError):
                mirror.transfer(6, 8, amount)
        with self.assertRaises(ValueError):
            mirror.burn(8, 4)
        self.assertEqual(mirror.balances, {6: 1, 8: 3})
        self.assertFalse(mirror.burns)

    def test_export_shape(self):
        for serial, quantity in ((1, 2), (0, 0), (0, 2**63), (2**64, 1)):
            with self.assertRaises(ValueError):
                Mirror(serial, quantity)


if __name__ == "__main__":
    unittest.main()
