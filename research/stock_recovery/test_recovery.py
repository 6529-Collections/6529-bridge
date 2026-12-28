"""Quick checks without a block archive, Solidity compiler or local chain."""

import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from eth_hash.auto import keccak

from research.stock_index.index import PROFILES
from research.stock_windows.origins import Y, Z
from tools.r19.compact import hx, read

from .audit import compare, retained
from .builder import Builder, inventory
from .meter import CLOCKS
from .run import prior


class Index:
    def __init__(self, slots, files):
        self.height = len(slots)
        self.slot = lambda h: slots[h - 1]
        digest = sha256()
        for name, data in files:
            for part in (name.encode(), data):
                digest.update(len(part).to_bytes(8, "big") + part)
        self.tip = {"openingCount": len(files), "openingsSha256": digest.hexdigest()}


class RecoveryTests(unittest.TestCase):
    def test_roster_change_preserved_the_accepted_endpoint(self):
        directory = Path(__file__).parent
        report = read(directory / "results-z.json")
        control = read(directory / "turnover.json")
        day = next(r for r in report["runs"] if r["days"] == 13)
        self.assertEqual(report["bootstrap"], hx(CLOCKS["z"].pin))
        self.assertEqual(control["bootstrap"], report["bootstrap"])
        self.assertEqual(control["tipSha256"], day["tipSha256"])
        self.assertEqual(control["success"], day["success"])
        self.assertEqual(control["root"], day["terminal"]["root"])
        self.assertEqual(control["participantMask"], day["terminal"]["participants"])
        self.assertEqual(control["priorToCurrent"], [0, 1, 2, 3, 4, None])
        self.assertEqual(control["participation"]["windows"], [31, 31, 31])
        self.assertEqual(len(control["attempts"]), 2)
        for attempt in control["attempts"]:
            self.assertEqual(
                attempt["revertSelector"], hx(keccak(b"WrongRoster()")[:4])
            )
        self.assertEqual(
            control["rejected"]["gas"],
            sum(attempt["gas"] for attempt in control["attempts"]),
        )

    def test_closed_profiles_have_separate_verifiers(self):
        for profile, expected in (("y", Y), ("z", Z)):
            self.assertEqual(CLOCKS[profile].start, expected.start)
            self.assertEqual(PROFILES[profile][0], expected.name)
            self.assertEqual(PROFILES[profile][2], expected.inputs)
        for attribute in ("pin", "init", "runtime"):
            self.assertNotEqual(
                getattr(CLOCKS["y"], attribute), getattr(CLOCKS["z"], attribute)
            )

    def test_only_timing_and_report_file_digest_can_differ(self):
        row = {
            "runSha256": "a",
            "wallMs": 3,
            "takeover": {"after": 7, "ms": 1},
            "receiptsSha256": "r",
        }
        ref = {"runtime": "v", "bootstrap": "b", "runs": [row]}
        other = row | {"runSha256": "b", "wallMs": 4, "takeover": {"after": 7, "ms": 5}}
        compare(ref | {"runs": [other]}, ref)
        self.assertEqual(row["takeover"]["ms"], 1)
        for change in ({"receiptsSha256": "s"}, {"takeover": {"after": 6, "ms": 1}}):
            with self.assertRaisesRegex(ValueError, "different rehearsal"):
                compare(ref | {"runs": [row | change]}, ref)

    def test_material_order_and_missing_start(self):
        with TemporaryDirectory() as name:
            root = Path(name)
            entries = [
                ("4.json", b"a"),
                ("p4.json", b"b"),
                ("h5.json", b"c"),
                ("7.json", b"d"),
            ]
            for key, data in entries + [("future.json", b"unsealed")]:
                (root / key).write_bytes(data)
            reader = SimpleNamespace(
                index=Index([31, 32, 33, 42, 56], entries), material=root
            )
            self.assertEqual(list(inventory(reader)), [e[0] for e in entries])
            (root / "p4.json").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "different native openings"):
                inventory(reader)

    def test_opening_must_be_in_the_seal(self):
        b = Builder.__new__(Builder)
        b.names = {}
        with self.assertRaisesRegex(ValueError, "unobserved native proof"):
            b.opening("unobserved.json", {})

    def test_prior_uses_previous_selected_height(self):
        first = b"A" * 32
        second = b"B" * 32
        route = {
            "handover": [
                {"root": hx(second), "height": 2320, "epoch": 331, "slot": 2648}
            ]
        }
        start = (None, None, first)
        self.assertEqual(prior(route, 0, start), (first, 0, 0))
        self.assertEqual(prior(route, 1, start), (second, 2320, 331))

    def test_retained_bytes(self):
        payload = b"\x00abc"
        row = {
            "number": 1,
            "dataFile": "transactions/1.bin",
            "size": 4,
            "zero": 1,
            "nonzero": 3,
            "gas": 21000,
            "gasLimit": 16_000_000,
            "calldata": hx(keccak(payload)),
            "sha256": sha256(payload).hexdigest(),
        }
        with TemporaryDirectory() as name:
            root = Path(name)
            (root / "transactions").mkdir()
            path = root / row["dataFile"]
            path.write_bytes(payload)
            self.assertEqual(retained(root, row), payload)
            path.write_bytes(b"abc\x00")
            with self.assertRaisesRegex(ValueError, "wrong retained transaction"):
                retained(root, row)
            with self.assertRaisesRegex(ValueError, "wrong input name"):
                retained(root, dict(row, dataFile="another.bin"))
