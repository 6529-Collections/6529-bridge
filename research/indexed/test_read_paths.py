"""Cross-check the public read fixtures without compiling or starting Anvil."""
import json
import unittest
from unittest.mock import patch

from eth_abi import decode
from eth_hash.auto import keccak

from . import read_paths as r


class OpeningFixtureTest(unittest.TestCase):
    def test_openings_at_both_native_heights(self):
        first, second = [r.openings(h) for h in (296, 304)]
        for height, records in ((296, first), (304, second)):
            rating, absent, finality = records
            for item in records:
                self.assertEqual(int.from_bytes(item.proof[74:82], "big"), height)
                self.assertEqual(item.proof[:458], rating.proof[:458])
            self.assertEqual(int.from_bytes(rating.value[4:20], "big", signed=True), 36)
            self.assertEqual(int.from_bytes(rating.value[20:], "big"), 1)
            self.assertNotEqual(absent.key, rating.key)
            self.assertEqual(absent.value, b"")
            self.assertEqual(absent.proof[-132:], rating.proof[-132:])
            self.assertEqual(finality.key, bytes.fromhex("0c1a"))
        self.assertNotEqual(first[0].proof[:458], second[0].proof[:458])
        self.assertEqual(first[0].value, second[0].value)
        self.assertNotEqual(first[2].value, second[2].value)

    def test_native_table_and_atomic_calldata_match_each_route(self):
        prefix = r.verified(r.HERE / "fixtures" / "weights-07.bin", r.WEIGHTS)
        totals = [int.from_bytes(prefix[i:i+4], "big") for i in range(0, len(prefix), 4)]
        self.assertEqual(len(totals), 4096)
        self.assertEqual(totals[-1], 4_030_384_128)
        self.assertTrue(all(a < b for a, b in zip([0] + totals, totals)))
        for profile in ("choice", "cached"):
            test = json.loads((r.HERE / (profile + ".json")).read_bytes())["tests"]["two"]
            for packet in test["steps"]:
                step = r.Step.load(packet, test["latest"])
                self.assertEqual(keccak(prefix), step.claim[64:96])
                preview = r.preview_args(step)
                self.assertLessEqual(4 + len(preview), 125_000)
                stage, _, _, low, high, proof = decode(["bytes32"] * 3 + ["uint256"] * 2 + ["bytes"], preview)
                self.assertEqual(stage, r.STAGES[packet["height"]])
                self.assertEqual(proof, decode(["bytes", "bytes"], step.last[4:])[1])
                self.assertEqual(low.to_bytes(16, "little") + high.to_bytes(16, "little"),
                                 keccak(r.IV + step.claim[:32]))
                for item in r.openings(step.height):
                    args = r.atomic(step, item)
                    self.assertLessEqual(4 + len(args), 125_000)
                    fields = decode(["bytes", "bytes", "bytes32", "bytes", "bytes", "uint64"], args)
                    self.assertEqual(fields[:2], decode(["bytes", "bytes"], step.last[4:]))
                    self.assertEqual(fields[2:], (step.root, item.key, item.proof, step.native_ms))

    def test_another_height_cannot_replace_the_pinned_opening(self):
        with patch.dict(r.OPENINGS, {296: r.OPENINGS[304]}):
            with self.assertRaisesRegex(ValueError, "open-296.bin"):
                r.openings(296)
