"""Small controls for the 32/64 boundary. The signed replay is separate."""

from unittest import TestCase

from eth_abi import encode

from .replay import _check_seen


class Membership(TestCase):
    def setUp(self):
        self.old = [(None, None, None, i.to_bytes(32, "big"), i + 1) for i in range(64)]
        self.support = {0, 31, 32, 63}
        self.item = dict(epoch=34, bitmap="0x0100008001000080", weight=130)

    def read(self, name, epoch, kid):
        self.assertEqual((name, epoch), ("seen", 34))
        return encode(["bool"], [int.from_bytes(kid, "big") in self.support])

    def test_both_halves(self):
        self.assertEqual(_check_seen(self.read, self.old, self.item), [0, 31, 32, 63])

    def test_missing_high_position(self):
        self.support.remove(63)
        with self.assertRaisesRegex(ValueError, "different old participation"):
            _check_seen(self.read, self.old, self.item)

    def test_wrong_high_weight(self):
        self.item["weight"] -= 64
        with self.assertRaisesRegex(ValueError, "different old participation"):
            _check_seen(self.read, self.old, self.item)
