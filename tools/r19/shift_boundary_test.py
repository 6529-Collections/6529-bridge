"""Cross-check the saved conditional transition without the original export."""

from hashlib import sha256
from unittest import TestCase

from eth_abi import decode, encode
from eth_hash.auto import keccak

from . import native_relay as wire
from .sepolia import ROOT, raw
from .shift_boundary import END_SLOTS, PIN, SNAPSHOT, TYPES


class ShiftBoundaryTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (ROOT / "fixtures/r19/native/shift/boundary.abi").read_bytes()
        cls.start, cls.prior, cls.old, cls.incoming, cls.batches = decode(TYPES, cls.data)

    def test_snapshot_and_original_relay_calldata(self):
        self.assertLess(len(self.data), 160000)
        self.assertEqual(sha256(self.data).hexdigest(), "7eb6aa037f7d980f70ca0a462145b10126fd41e46fa14dd8ba504608ca46cde0")
        self.assertEqual(wire.pin(self.start), raw(PIN))
        self.assertEqual(keccak(encode([SNAPSHOT], [self.prior])).hex(),
                         "19878f40991909709962f00e958639d40ad6daa48b76869bb148caf017c0dcb8")
        self.assertEqual(self.prior[3], tuple(e[3] for e in self.old))
        self.assertEqual(self.prior[4], (31,) * 7 + (0,))
        slot = 832
        selector = keccak(f"relay({wire.FRAME}[])".encode())[:4]
        for (frames, digest, _, _, _), end in zip(self.batches, END_SLOTS, strict=True):
            self.assertEqual(keccak(selector + encode([wire.FRAME + "[]"], [frames])), digest)
            for block, fields, *_ in frames:
                slot += 1
                self.assertEqual(int.from_bytes(block[44:52], "big"), slot)
                self.assertEqual(fields[2:5], (slot - 12, wire.FIRST_DAY * wire.DAY_MS + slot * 300000, slot // 8))
                self.assertEqual(fields[1], 3 if slot < 864 else 4)
            self.assertEqual(slot, end)

    def test_signed_old_vote_and_new_roster(self):
        _, _, prior_head, _, before = self.batches[3]
        (frame,), _, _, _, after = self.batches[4]
        block, fields, _, _, votes, _ = frame
        self.assertEqual(len(votes), 1)
        # Final body section at 864 is VOTES with a single 256-byte item.
        self.assertEqual(block[-266:-256], bytes.fromhex("00030000000100000100"))
        vote = block[-256:]
        self.assertEqual(int.from_bytes(vote[:8], "big"), 863)
        self.assertEqual(vote[8:40], prior_head)
        self.assertEqual(before[2], after[3])
        self.assertEqual(vote[40:80], (106).to_bytes(8, "big") + before[2][1])
        self.assertEqual(vote[80:120], (107).to_bytes(8, "big") + after[2][1])
        self.assertEqual(vote[120:152], self.prior[2])
        self.assertEqual(fields[11], self.batches[0][0][-1][1][12])
        self.assertNotEqual(fields[11], vote[120:152])
        self.assertEqual(self.old[1][3], self.incoming[1][3])
        self.assertEqual(after[4] - before[5], self.old[1][6])
        self.assertNotEqual(after[4] - before[5], self.incoming[1][6])
