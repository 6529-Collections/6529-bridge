"""Check the local enrollment, scheduling and export comparisons without a signer."""

import copy
from hashlib import sha256
import unittest

from eth_abi import encode
from eth_hash.auto import keccak

from . import daily_sync as sync, native_daily as live, synchronized as standing


def word(i):
    return i.to_bytes(32, "big")


def public(i):
    return i.to_bytes(40, "big")


def evidence():
    sample = {"day": sync.FIRST, "root": word(1).hex(), "roster": word(2).hex(),
              "network": word(3).hex(), "basis": word(4).hex(), "walletRoot": word(5).hex(),
              "block": word(6).hex(), "boundary": sync.FIRST * 86400, "cutoff": 400, "tdh": 20, "total": 21}
    sample["seats"] = sorted((sha256(word(i)).hexdigest(), i) for i in range(1, 7))
    roster = bytes.fromhex("53070001") + sync.FIRST.to_bytes(4, "big") + word(4) + (6).to_bytes(4, "big")
    for i in range(1, 7):
        roster += word(i) + bytes(80) + i.to_bytes(8, "big") + bytes(32)
    names = ("root", "weight basis", "networkTDH", "roster")
    report = dict(valid=True, complete=True, level="STRONG", unchecked=[], grants_left_out=[], flags=["FINAL"],
                  cycle_day=sync.FIRST, cycle_root=sample["root"], roster_root=sample["roster"],
                  signing_accounts=6, signed_weight=21, w=21, full=[dict(check=n, ok=True) for n in names])
    return sample, roster, [copy.deepcopy(report) for _ in range(6)]


class DayTests(unittest.TestCase):
    def test_all_reports_and_every_seat_must_match(self):
        sample, roster, reports = evidence()
        sync.match_export(sample, roster, reports)
        with self.assertRaises(ValueError):
            sync.match_export(sample, roster, reports[1:])
        for key, bad in (("complete", False), ("flags", []), ("unchecked", ["grants"]),
                         ("full", []), ("signed_weight", 20), ("cycle_day", sync.FIRST + 1)):
            other = copy.deepcopy(reports)
            other[-1][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                sync.match_export(sample, roster, other)
        first, second = sample["seats"][:2]
        sample["seats"][:2] = [(first[0], second[1]), (second[0], first[1])]
        with self.assertRaises(ValueError):
            sync.match_export(sample, roster, reports)

    def test_renewal_is_a_different_duty_on_the_final_day_only(self):
        network, ids, day = sync.fields(evidence()[0])
        keys = [public(i) for i in range(1, 7)]
        start = sync.key_pin(network, ids, sync.FIRST, keys)
        final_day = sync.FIRST + 2
        data = (network, start, word(3), word(4))
        vote = sync.message(final_day, *data)
        renew = sync.message(final_day, *data, renew=True)
        self.assertEqual(len(vote), 40)
        self.assertEqual(renew[:8], vote[:8])
        self.assertNotEqual(renew[8:], vote[8:])
        for offset in (-1, 1):
            with self.assertRaises(ValueError):
                sync.message(final_day + offset, *data, renew=True)
        self.assertEqual(len(sync.day_hash(day)), 32)
        with self.assertRaises(ValueError):
            sync.key_pin(network, ids, sync.FIRST, keys[1:] + [keys[1]])

    def test_scheduled_day_depends_on_start_and_previous_cycle(self):
        network, ids, day = sync.fields(evidence()[0])
        keys = tuple(public(i) for i in range(1, 7))
        start = (network, day[3], word(7), word(8), ids, keys)
        self.assertEqual(live.pin(start), keccak(encode(["uint64", live.START], [live.FIRST, start])))
        d = (live.FIRST, *day[1:6], live.FIRST * 86400, *day[7:])
        m = live.message(start, d[3], d)
        self.assertEqual(m[:8], live.FIRST.to_bytes(8, "big"))
        self.assertNotEqual(m, live.message((*start[:3], word(9), ids, keys), d[3], d))
        with self.assertRaises(ValueError):
            live.message(start, bytes(32), d)
        with self.assertRaises(ValueError):
            live.pin((*start[:4], ids[::-1], keys))
        with self.assertRaises(ValueError):
            live.pin((*start[:5], keys[:-1] + keys[:1]))

    def test_synchronized_replay_has_a_fixed_registry_and_participation(self):
        ids, keys, shares = standing.decode(standing.TYPES, standing.PUBLIC.read_bytes())
        self.assertEqual(standing.registration(ids, keys).hex(),
                         "1b7062b3d0a3fcbaaba9d115c906f91320e67c4b9b36456db3126f2728d812c9")
        self.assertEqual([mask for mask, _ in shares], [31, 62, 55])
        for (mask, sigs), leaf in zip(shares, (0, 12, 17), strict=True):
            self.assertEqual(len(sigs), mask.bit_count() * 2264)
            self.assertEqual({int.from_bytes(sigs[i:i + 4], "big") for i in range(0, len(sigs), 2264)}, {leaf})
        with self.assertRaises(ValueError):
            standing.registration(ids[::-1], keys)
        with self.assertRaises(ValueError):
            standing.registration(ids, [keys[0]] * 6)
