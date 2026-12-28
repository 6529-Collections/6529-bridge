"""Checks on the asset schedule's listed accounts, signed flows and checkpoints."""

from copy import deepcopy
import json
import unittest

from .assets import check_assets
from .codec import ZERO, hx, raw
from .replay import ASSET_FILE, replay


class AssetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = json.loads(ASSET_FILE.read_text())
        cls.rosters = dict(enumerate(cls.source["rosters"], 18))
        cls.states = {}
        for row in cls.source["blocks"]:
            state = raw(row["state"], 18*32)
            cls.states[row["slot"]] = [state[i:i+32] for i in range(0, len(state), 32)]

    def test_activation_outbox_and_settlement_finality(self):
        answers = replay(self.source, checked_assets=True)
        self.assertEqual(len(answers), 59)
        self.assertEqual(sum(r["txCount"] for r in self.source["blocks"]), 11)
        for slot in (456, 458, 472, 482):
            index = slot - 432
            digest = self.source["blocks"][index]["root"]
            self.assertNotEqual(answers[index+7][2], digest)
            self.assertEqual(answers[index+8], (index+16, index+8, digest))
        self.assertNotIn(44, [height for _, height, _ in answers])
        self.assertNotEqual(self.states[455][17], self.states[456][17])
        self.assertEqual(self.states[457][15], ZERO)
        self.assertEqual(self.states[458][15], raw(self.source["mint"]["root"]))
        self.assertEqual(self.states[468][15], raw(self.source["entries"][1]["root"]))
        self.assertEqual(self.states[490][15], self.states[468][15])

    def test_reject_changed_schedule_or_outbox(self):
        data = deepcopy(self.source)
        data["rules"]["schedule"][-1]["version"] = 20
        with self.assertRaisesRegex(ValueError, "activation"):
            replay(data, checked_assets=True)
        data = deepcopy(self.source)
        data["outboxIds"].reverse()
        with self.assertRaisesRegex(ValueError, "state roots"):
            replay(data, checked_assets=True)

    def test_reject_wrong_branch_on_account_proof(self):
        data = deepcopy(self.source)
        tx = data["blocks"][5]["txs"][1]
        encoded = bytearray(raw(tx["encoded"], None))
        encoded[181+70+8] ^= 1
        tx["encoded"] = hx(encoded)
        with self.assertRaisesRegex(ValueError, "account proof"):
            check_assets(data, self.states, self.rosters)

    def test_reject_wrong_event_or_settlement_order(self):
        data = deepcopy(self.source)
        data["blocks"][466-432]["events"].reverse()
        with self.assertRaisesRegex(ValueError, "Ethereum events"):
            check_assets(data, self.states, self.rosters)
        states = deepcopy(self.states)
        states[481][11] = states[482][11]
        with self.assertRaisesRegex(ValueError, "pending Ethereum head"):
            check_assets(self.source, states, self.rosters)

    def test_reject_wrong_cumulative_opening(self):
        data = deepcopy(self.source)
        data["entries"][1]["siblings"] = [hx(ZERO)]
        with self.assertRaisesRegex(ValueError, "asset outbox openings"):
            check_assets(data, self.states, self.rosters)
