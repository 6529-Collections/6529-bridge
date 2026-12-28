"""Receipt conservation and schedule tests using only checked-in totals."""

import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from . import FILES, SIZES
from .model import ATTEMPT_WEI, ETH, GWEI, MINUTES, compare, load


class PopulationBudget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load()
        cls.runs = compare(cls.data)["sizes"]

    def test_input_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            changed = load()
            changed["13796"]["runs"]["FastVote"]["calls"]["points"][1] -= 1
            path = Path(tmp) / "other.json"
            path.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "unexpected receipt"):
                load(path)

    def test_every_receipt_once(self):
        self.assertEqual(set(self.runs), set(map(str, SIZES)))
        for size, runs in self.runs.items():
            self.assertEqual(set(runs), set(FILES))
            for name, report in runs.items():
                calls = self.data[size]["runs"][name]["calls"]
                self.assertEqual(calls["votes"][0], 9)
                self.assertEqual(calls["draw"][0], 2)
                self.assertEqual(calls["repeat"][0], 1)
                self.assertEqual("prepare" in calls, name == "UnitVote")
                self.assertEqual("points" in calls, name != "UnitVote")
                m = report["measuredComponents"]
                for index, key in enumerate(("transactions", "gas", "bytes")):
                    self.assertEqual(
                        sum(r[index] for r in calls.values()),
                        sum(
                            m[k][key] for k in ("cold", "duplicate", "readerWithQuery")
                        ),
                    )
                    self.assertEqual(
                        m["cold"][key], m["shared"][key] + m["firstOfDay"][key]
                    )
                    self.assertEqual(
                        m["firstOfDay"][key], m["installation"][key] + m["refresh"][key]
                    )

    def test_integrated_fast(self):
        m = self.runs["13796"]["FastVote"]["measuredComponents"]
        self.assertEqual(m["cold"]["gas"], 767_555_436)
        self.assertEqual(m["ballots"]["gas"], 37_104_443)
        self.assertEqual(m["refresh"]["gas"], 11_549_412 + 37_104_443 + 7_098_395)
        self.assertEqual(m["refresh"]["transactions"], 12)
        self.assertEqual(m["refresh"]["bytes"], 142_800)

    def test_crossover_on_second_link(self):
        for runs in self.runs.values():
            unit = runs["UnitVote"]["measuredComponents"]
            for name in ("PageVote", "FastVote"):
                run = runs[name]
                alt = run["measuredComponents"]
                for key, label in (
                    ("cold", "breakEvenCold"),
                    ("firstOfDay", "breakEvenNewDay"),
                ):
                    self.assertEqual(run[label], 2)
                    self.assertGreater(alt[key]["gas"], unit[key]["gas"])
                    self.assertLess(
                        alt[key]["gas"] + alt["refresh"]["gas"],
                        unit[key]["gas"] + unit["refresh"]["gas"],
                    )

    def test_cadence_costs(self):
        for runs in self.runs.values():
            for report in runs.values():
                m = report["measuredComponents"]
                for minutes in MINUTES:
                    annual = report["annualByMinutes"][str(minutes)]
                    links = 525600 // minutes
                    daily = annual["daily"]
                    self.assertEqual(daily["links"], links)
                    self.assertEqual(
                        daily["gas"],
                        m["cold"]["gas"]
                        + 364 * m["installation"]["gas"]
                        + (links - 1) * m["refresh"]["gas"],
                    )
                    self.assertEqual(
                        annual["coldEach"]["gas"], links * m["cold"]["gas"]
                    )
                    self.assertEqual(annual["dailyExtraOldLink"]["links"], links + 364)
                    self.assertEqual(
                        annual["dailyExtraOldLink"]["gas"] - daily["gas"],
                        364 * m["refresh"]["gas"],
                    )
                    for gwei in GWEI:
                        cost = daily["byGwei"][str(gwei)]
                        direct = daily["gas"] * gwei * 10**9 + links * ATTEMPT_WEI
                        loser = links * (
                            m["duplicate"]["gas"] * gwei * 10**9 + ATTEMPT_WEI
                        )
                        self.assertEqual(Decimal(cost["directETH"]) * ETH, direct)
                        self.assertEqual(Decimal(cost["raceETH"]) * ETH, direct + loser)

    def test_retained_points_still_reload_roster(self):
        annual = self.runs["13796"]["FastVote"]["annualByMinutes"]["1440"]
        keep = annual["dailyKeepPoints"]["gas"]
        self.assertEqual(annual["daily"]["gas"] - keep, 364 * 559_534_202)
        self.assertEqual(
            keep - annual["singleInstall"]["gas"], 364 * (136_520_826 + 10_189_498)
        )
        self.assertEqual(
            annual["daily"]["byGwei"]["5"]["directETH"], "1390.708409500000000000"
        )

    def test_recovery_charges_each_intervening_day(self):
        for runs in self.runs.values():
            for report in runs.values():
                m = report["measuredComponents"]
                for days, gap in report["gapWork"].items():
                    expected = int(days) * m["firstOfDay"]["gas"]
                    self.assertEqual(gap["nextAlreadyAuthorizedGas"], expected)
                    self.assertEqual(
                        gap["needsOldTailGas"], expected + m["refresh"]["gas"]
                    )
