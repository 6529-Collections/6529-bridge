"""Exercise the real CLI format at three independently captured block roots."""

import json
from unittest import TestCase

from .daily_wallet import verify
from .local_record import FINALITY, META, LocalReader, day_keys, decode_bundle, nic_keys
from .sepolia import ROOT, raw
from .validator_window import past

FIX = ROOT / "fixtures/r19/local-record"
NET = bytes.fromhex("71a2a9e8a314264412527d88f388d7676024391c95af693cb54338fef32219eb")
WALLET = raw(json.loads((FIX / "seats.json").read_bytes())[0]["wallet"])
KEYS = day_keys(20746, WALLET)


def bundle(height, keys):
    doc = json.loads((FIX / f"h{height}.json").read_bytes())
    by_key = {raw(p["key"]): p for p in doc["proofs"]}
    doc["proofs"] = [by_key[key] for key in keys]
    return json.dumps(doc).encode()


class FakeClock:
    def __init__(self, samples):
        self.at = 0
        self.calls = []
        self.samples = iter(samples)

    def wait(self, seconds):
        self.at += seconds

    def read(self, keys, timeout):
        self.calls.append((self.at, keys))
        self.at += 0.1
        height = next(self.samples)
        return bundle(height, keys) if height is not None else None

    def client(self):
        return LocalReader(NET, self.read, lambda: self.at, self.wait)


class LocalRecordTest(TestCase):
    def test_day_absent_then_available(self):
        clock = FakeClock([16, 24, 24])
        client = clock.client()
        with self.assertRaises(LookupError):
            client.day(WALLET)
        snap = client.day(WALLET)
        self.assertEqual([k for _, k in clock.calls], [(FINALITY, META), (FINALITY, META), KEYS])
        self.assertEqual(snap.block.root.hex(), "018c3f9c77323f45e7ecc8b59f88ccded3baeee4ff1eae35e20899e68219351c")
        self.assertEqual(snap.record, (FIX / "h24.bin").read_bytes())
        for (a, _), (b, _) in zip(clock.calls, clock.calls[1:]):
            self.assertGreaterEqual(b - a, 1.3)

    def test_same_wallet_day_earlier_voting_basis(self):
        opening = json.loads((FIX / "opening.json").read_bytes())
        _, wallet, proof = verify(opening)
        self.assertEqual(wallet, WALLET)
        self.assertEqual(proof[0][2], 25663)
        first = FINALITY, META, KEYS[-1]
        before = decode_bundle(bundle(16, first), first, NET)
        self.assertIsNone(before.proofs[1][2])
        self.assertEqual(int.from_bytes(before.proofs[2][2][70:78], "big"), 1)
        self.assertEqual(int.from_bytes(before.proofs[2][2][78:82], "big"), 20745)
        for height, weight, day in [(24, 1, 20745), (63, 25663, 20746)]:
            snap = decode_bundle(bundle(height, KEYS), KEYS, NET)
            auth = snap.proofs[3][2]
            self.assertEqual(snap.block.words[9], raw(opening["root"]))
            self.assertEqual(snap.proofs[2][2], raw(opening["dayValue"])[4:])
            self.assertEqual(auth[12:32], wallet)
            self.assertEqual(int.from_bytes(auth[70:78], "big"), weight)
            self.assertEqual(int.from_bytes(auth[78:82], "big"), day)

    def test_retry_returns_whole_requested_epoch(self):
        clock = FakeClock([None, 24, None, 63])
        snap = clock.client().day(WALLET, known_day=20746, epoch=8)
        self.assertEqual(snap.record, (FIX / "h63.bin").read_bytes())
        self.assertEqual(past(snap.block, snap.proofs[0][1])[0], 6)
        self.assertTrue(all(k == KEYS for _, k in clock.calls))

    def test_stop_on_missed_or_unavailable_epoch(self):
        clock = FakeClock([63])
        with self.assertRaisesRegex(ValueError, "missed checkpoint"):
            clock.client().capture(KEYS, epoch=7)
        clock = FakeClock([None, None])
        with self.assertRaises(TimeoutError):
            clock.client().capture(KEYS, timeout=2)

    def test_day_refresh_cannot_advance_an_explicit_epoch(self):
        clock = FakeClock([24, 63])
        with self.assertRaisesRegex(ValueError, "missed checkpoint"):
            clock.client().day(WALLET, epoch=3)
        self.assertEqual([k for _, k in clock.calls], [(FINALITY, META), KEYS])
        clock = FakeClock([24])
        with self.assertRaises(TimeoutError):
            clock.client().day(WALLET, timeout=1)
        self.assertEqual(len(clock.calls), 1)
        with self.assertRaisesRegex(ValueError, "wrong response"):
            decode_bundle(bundle(24, KEYS), day_keys(20745, WALLET), NET)

    def test_late_or_unavailable_read_never_becomes_current(self):
        clock = FakeClock([24])

        def late(keys, timeout):
            clock.wait(timeout)
            return bundle(24, keys)

        client = LocalReader(NET, late, lambda: clock.at, clock.wait)
        with self.assertRaisesRegex(TimeoutError, "late local read"):
            client.capture(KEYS, timeout=2)
        with self.assertRaisesRegex(TimeoutError, "local read interval"):
            client.capture(KEYS, timeout=1)

    def test_cannot_mix_two_valid_snapshots_or_different_keys(self):
        earlier = json.loads(bundle(24, KEYS))
        later = json.loads(bundle(63, KEYS))
        for field in ("record", "proofs"):
            mixed = dict(earlier, **{field: later[field]})
            with self.assertRaises(ValueError):
                decode_bundle(json.dumps(mixed).encode(), KEYS, NET)
        for keys in (KEYS[::-1], KEYS[:1] * 4, nic_keys(WALLET, NET), (b"0",), (), KEYS + (NET,)):
            with self.assertRaises(ValueError):
                decode_bundle(bundle(24, KEYS), keys, NET)
        with self.assertRaises(ValueError):
            decode_bundle(bundle(24, KEYS), KEYS, bytes(32))
