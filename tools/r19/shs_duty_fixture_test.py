"""Local checks on the public SHS export encoder, without signing."""

import unittest
from hashlib import sha256
from pathlib import Path

from eth_abi import decode

from . import shs_duty_fixture as wire

FIX = Path(__file__).resolve().parents[2] / "fixtures/r19/shs"
CONFIG_PIN = bytes.fromhex("f531f09d04e4d6dd15c6c9171a669a416c42fecbe6b8fc5352cc06b2b415e53b")
GRANT_PIN = bytes.fromhex("1d3135ac3109b27d2a9becf2748c6c3fc386078da89912a62090dc9e98f2312b")


def hx(data):
    return "0x" + data.hex()


class DutyFixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (FIX / "duties.abi").read_bytes()
        _, (day,), rows = decode(wire.WIRE, cls.data)
        cls.grants = day[2]
        cls.sample = next(row for row in rows if row[0] == 1)

    def setUp(self):
        role, slot, included, index, key_id, digest, leaf, message, signature = self.sample
        self.row = {
            "role": role,
            "duty_slot": slot,
            "inclusion_slot": included,
            "index": index,
            "key_id": hx(key_id),
            "public": hx(self.grants[index][3][role - 1]),
            "leaf": leaf,
            "native_digest": hx(digest),
            "message": hx(message),
            "signature": hx(signature),
        }
        self.args = (role, slot, included, index, digest, self.grants, CONFIG_PIN, GRANT_PIN)

    def test_only_reviewed_sample(self):
        self.assertEqual(sha256(self.data).hexdigest(), wire.SAMPLE)
        self.assertEqual(wire.duty(self.row, *self.args), self.sample)
        with self.assertRaisesRegex(ValueError, "different frozen manifest"):
            wire.fixture(b"{}", b"{}")

    def test_exact_primitive_fields(self):
        for change in (
            {"role": True},
            {"extra": 0},
            {"index": -1},
            {"native_digest": hx(bytes(32))},
            {"key_id": hx(bytes(32))},
            {"public": hx(bytes(40))},
            {"signature": hx(bytes(2263))},
            {"message": self.row["message"].upper()},
            {"leaf": self.row["leaf"] + 1},
        ):
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                wire.duty({**self.row, **change}, *self.args)

    def test_leaf_in_signature_and_signed_message(self):
        vector = bytearray(self.sample[-1])
        vector[3] ^= 1
        with self.assertRaisesRegex(ValueError, "physical leaf"):
            wire.duty({**self.row, "signature": hx(vector)}, *self.args)
        with self.assertRaisesRegex(ValueError, "wrong message"):
            wire.duty(self.row, *self.args[:-1], CONFIG_PIN)

    def test_vote_window_is_epoch_based(self):
        last = (self.row["duty_slot"] // 8 + 2) * 8 - 1
        for included in (self.row["duty_slot"], last + 1):
            with self.assertRaisesRegex(ValueError, "outside inclusion window"):
                wire.duty({**self.row, "inclusion_slot": included}, *self.args[:2], included, *self.args[3:])
        result = wire.duty({**self.row, "inclusion_slot": last}, *self.args[:2], last, *self.args[3:])
        self.assertEqual(result[2], last)
        self.assertEqual(result[7:], self.sample[7:])

    def test_vote_input_matches_its_fields(self):
        # Signed slot 287 carried by slot 288 in the original BLS replay.
        network = bytes.fromhex("71a2a9e8a314264412527d88f388d7676024391c95af693cb54338fef32219eb")
        head = bytes.fromhex("29f0b4cb8e1b6aefa7f78eb593445d12651f75bafdde7a0caa75f988e8e694ef")
        start = bytes.fromhex("a3957779a4195a80c5c3d067ba8217f9976b6f598f2d7b75c720d9ad4f67a1c3")
        end = bytes.fromhex("8e415b6a6a10a49ae2e7c343b50f950839e842d0baa4a59133ee8c9baf208d1e")
        roster = bytes.fromhex("f0c25d8b1556df2ee143f8c323d7c91fa053f68857fb9f5a99c2a633e81a85bc")
        encoded = (
            (287).to_bytes(8, "big")
            + head
            + (34).to_bytes(8, "big")
            + start
            + (35).to_bytes(8, "big")
            + end
            + roster
        )
        vote = {
            "slot": 287,
            "head": hx(head),
            "source": {"epoch": 34, "root": hx(start)},
            "target": {"epoch": 35, "root": hx(end)},
            "roster_root": hx(roster),
            "input": hx(encoded),
        }
        self.assertEqual(
            wire.vote_digest(network, roster, vote).hex(),
            "4ba5098d2c3ac2c05ebcbc802cd377ab422c3c95893aea44d49d3be98f44f000",
        )
        vote["head"] = hx(end)
        with self.assertRaisesRegex(ValueError, "different vote bytes"):
            wire.vote_digest(network, roster, vote)


if __name__ == "__main__":
    unittest.main()
