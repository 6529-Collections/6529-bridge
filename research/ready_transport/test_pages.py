"""Exercise the bounded historical reader with no network endpoint or wallet."""

import unittest

from ethproof import sepolia_rotation as rotation
from research import status_snapshot as snapshot
from research.ready_snapshot.replay import INPUTS, pins

from .pages import BEACON, EXECUTION, PAGE, Index, Receiver, load, request, transfer
from .replay import authenticate, handoff, headroom


class StopBeforeSDK:
    @property
    def stdin(self):
        raise AssertionError("unconfirmed evidence reached the SDK")


class Delivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pins(snapshot.CHECKPOINT)
        cls.body, cls.update = load()
        cls.index = Index.for_bytes(cls.body, EXECUTION)
        cls.store, _ = rotation.replay()

    def test_interrupted_source_loses_only_partial_page(self):
        body, steps = transfer(self.index, self.body, 0, 0, True)
        self.assertEqual(body, self.body)
        self.assertEqual(len(steps), 2)
        self.assertEqual(
            steps[0], {"offset": 0, "received": 8 * PAGE + 3072, "saved": 8}
        )
        self.assertEqual(
            steps[1],
            {"offset": 8 * PAGE, "received": len(body) - 8 * PAGE, "saved": 20},
        )
        self.assertEqual(transfer(self.index, body, 0, 0)[0], body)
        update, log = transfer(Index.for_bytes(self.update, BEACON), self.update, 0, 0)
        self.assertEqual(log, [{"offset": 0, "received": 3477, "saved": 1}])
        inputs = authenticate(self.store, body, update)
        baseline = snapshot.replay(snapshot.CHECKPOINT)
        self.assertEqual(
            inputs, {k: baseline[k + ".json"].decode("ascii") for k in INPUTS}
        )

    def test_stale_or_missing_pages_cannot_complete(self):
        r = Receiver(self.index)
        request(r, self.body, PAGE + 17, 0, 0)
        self.assertEqual(len(r.pages), 1)
        for pos, payload in (
            (0, self.body[:PAGE]),
            (1, self.body[:PAGE]),
            (2, self.body[2 * PAGE : 3 * PAGE]),
        ):
            with self.subTest(position=pos), self.assertRaises(ValueError):
                r.accept(pos, payload)
        with self.assertRaises(ValueError):
            r.complete()
        self.assertEqual(len(r.pages), 1)
        request(r, self.body, len(self.body), 0, 0)
        self.assertEqual(r.complete(), self.body)

    def test_whole_objects_only(self):
        for body, update in (
            (self.body, b""),
            (self.body[:-1], self.update),
            (self.body, self.update + b"\x00"),
            (self.update, self.body),
        ):
            with self.assertRaises(ValueError):
                handoff(StopBeforeSDK(), self.store, body, update)
        with self.assertRaises(ValueError):
            pins("0x" + "44" * 32)

    def test_transport_integrity_alone_cannot_supply_the_prior_committee(self):
        other = rotation._bootstrap(rotation._load()["bootstrap"])
        self.assertEqual(other.period, 1446)
        with self.assertRaises(ValueError):
            handoff(StopBeforeSDK(), other, self.body, self.update)

    def test_time_margins_remain_separate(self):
        margin = headroom(0)
        self.assertEqual(
            [r["marginNs"] for r in margin.values()],
            [18257000000, 6257000000, -5743000000, -29743000000],
        )
        self.assertTrue(headroom(6257000000)["24"]["withinLimit"])
        self.assertFalse(headroom(6257000001)["24"]["withinLimit"])
        self.assertFalse(headroom(23398000000)["12"]["withinLimit"])
        for bad in (True, -1, 1.25):
            with self.assertRaises(ValueError):
                headroom(bad)
