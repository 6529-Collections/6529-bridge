"""Known-answer and rejection tests for the local FFG reader."""

from copy import deepcopy
import json
import unittest

from .replay import CHECKED_FILE, FILE, Finality, ZERO, hx, quorum, replay


def replace(source, path, replacement):
    data = deepcopy(source)
    value = data
    for step in path[:-1]:
        value = value[step]
    value[path[-1]] = replacement
    return data


class FinalityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = json.loads(FILE.read_text())

    def test_stall_and_recovery(self):
        answers = replay(self.source)
        changes = [(head, height) for head, height, _ in answers
                   if height and answers[head-2][1] != height]
        self.assertEqual(changes, [(10, 2), (12, 4), (14, 6), (16, 8), (18, 10),
                                   (30, 22), (32, 24), (34, 26)])
        for _, height, digest in answers:
            self.assertEqual(digest, self.source["blocks"][height-1]["root"] if height else hx(ZERO))
        self.assertEqual([row[1] for row in answers[17:29]], [10]*12)
        self.assertNotIn(20, [row[1] for row in answers])

    def test_quorum_uses_strict_floor_and_first_day(self):
        for x, f, boundary in [(1200, 0, 800), (0, 600, 200), (450, 600, 300)]:
            r = dict(w=1200, x=x, f=f)
            self.assertFalse(quorum(boundary, r))
            self.assertTrue(quorum(boundary + 1, r))

    def test_all_four_masks_and_precedence(self):
        # At epoch 9, the four cases point to old previous, old previous,
        # old current and old current respectively. The last case hits two.
        for prev, curr, bits, n, expected in [(6, 8, 7, 0, 6), (7, 8, 3, 0, 7),
                                            (5, 7, 3, 3, 7), (7, 8, 3, 3, 8)]:
            f = Finality(prev, curr, 0, bits)
            f.close(9, {8: 3, 9: n}, [dict(x=3, w=3, f=0)])
            self.assertEqual(f.finalized, expected)

    def test_reject_mismatched_material(self):
        for path, replacement in [
            (("anchorRoot",), hx(ZERO)),
            (("rules", "network"), hx(ZERO)),
            (("rules", "schedule", 1, "params"), "0x"),
            (("rules", "floorNum"), 0),
            (("rosters", 0, "entries", 0, "weight"), 1),
            (("rosters", 1, "root"), hx(ZERO)),
            (("blocks", 1, "counts", 0, "weight"), 1),
            (("blocks", 1, "votes", 0, "keyIndices"), [0, 0, 0]),
            (("blocks", 2, "votes"), []),
            (("blocks", 2, "votes", 0, "targetRoot"), hx(ZERO)),
            (("blocks", 5, "votes", 0, "sourceEpoch"), 1),
            (("blocks", 8, "auth"), []),
            (("blocks", 21, "finalizedEpoch"), 11),
            (("blocks", 23, "state"), self.source["blocks"][22]["state"]),
            (("blocks", 23, "header"), self.source["blocks"][22]["header"]),
            (("outboxIds", 0), hx(ZERO)),
        ]:
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    replay(replace(self.source, path, replacement))

    def test_reject_proposal_signature_even_when_block_root_is_unchanged(self):
        data = deepcopy(self.source)
        a, b = data["blocks"][:2]
        a["header"] = a["header"][:-192] + b["header"][-192:]
        with self.assertRaisesRegex(ValueError, "BLS signature"):
            replay(data)

    def test_reject_short_history(self):
        data = deepcopy(self.source)
        data["blocks"].pop()
        data["blockCount"] -= 1
        with self.assertRaisesRegex(ValueError, "incomplete"):
            replay(data)


class CheckedScheduleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = json.loads(CHECKED_FILE.read_text())

    def test_checkpoints_across_both_handovers(self):
        answers = replay(self.source, checked=True)
        self.assertEqual([head for head, _, _ in answers], list(range(8, 59)))
        changes = [(head, height) for i, (head, height, _) in enumerate(answers)
                   if height and height != answers[i-1][1]]
        self.assertEqual(changes, [(h, h-8) for h in range(16, 45, 2)] + [(56, 48), (58, 50)])
        for _, height, digest in answers:
            expected = self.source["blocks"][height-8]["root"] if height else hx(ZERO)
            self.assertEqual(digest, expected)

    def test_profiles_are_separate(self):
        with self.assertRaisesRegex(ValueError, "profile"):
            replay(self.source)
        with self.assertRaisesRegex(ValueError, "profile"):
            replay(json.loads(FILE.read_text()), checked=True)

    def test_reject_altered_schedule_starting_state_and_block_data(self):
        for path, replacement in [
            (("genesisFilesRoot",), hx(ZERO)),
            (("anchorMix",), hx(ZERO)),
            (("firstHeight",), 432),
            (("historyPrefix", 3), hx(ZERO)),
            (("scheduleFile",), "0x"),
            (("rules", "schedule", 5, "params"), "0x41100001"),
            (("rules", "schedule", 18, "slot"), 431),
            (("rules", "scheduleFaults"), ["invalid"]),
            (("rules", "rosterFixMs"), 36000000),
            (("blocks", 0, "justifiedRoot"), hx(ZERO)),
            (("blocks", 1, "txs", 0, "id"), hx(ZERO)),
            (("blocks", 1, "txs", 0, "ruUsed"), 0),
            (("blocks", 2, "txCount"), 0),
            (("blocks", 3, "txs", 0, "feePaid"), 0),
            (("blocks", 4, "voteCount"), 0),
            (("blocks", 24, "votes", 0, "rosterRoot"), self.source["rosters"][1]["root"]),
            (("blocks", 31, "finalizedEpoch"), 228),
        ]:
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    replay(replace(self.source, path, replacement), checked=True)

    def test_reject_reassigned_wallet_signature(self):
        data = deepcopy(self.source)
        a, b = data["blocks"][1]["txs"]
        a["signatures"] = b["signatures"]
        a["encoded"] = a["encoded"][:-158] + b["signatures"][2:]
        with self.assertRaisesRegex(ValueError, "wallet signer"):
            replay(data, checked=True)

    def test_reject_changed_signed_rating(self):
        data = deepcopy(self.source)
        tx = data["blocks"][2]["txs"][0]
        # The rating's signed int64 precedes priorVersion and the signature list.
        payload = bytearray.fromhex(tx["encoded"][2:])
        payload[-(79 + 8 + 1)] ^= 1
        tx["encoded"] = hx(payload)
        with self.assertRaisesRegex(ValueError, "wallet signer"):
            replay(data, checked=True)
