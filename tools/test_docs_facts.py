import json
import unittest

from tools.check_docs_facts import ROOT, verify_campaigns, verify_keccak, verify_routes


class FactsTest(unittest.TestCase):
    def test_campaign_config_and_guide_agree(self):
        text = (ROOT / "docs/testing.md").read_text(encoding="utf-8")
        config = (ROOT / "foundry.toml").read_text(encoding="utf-8")
        verify_campaigns(config, text)
        for old, new in [("10000", "9999"), ("2000", "1999"), ("true", "false")]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                verify_campaigns(config.replace(old, new), text)
        with self.assertRaises(ValueError):
            verify_campaigns(config, text.replace("10,000", "9,000"))

    def test_keccak_table_tracks_both_profiles(self):
        text = (ROOT / "docs/testing/keccak.md").read_text(encoding="utf-8")
        floors = json.loads((ROOT / "research/indexed/coverage_floors.json").read_bytes())
        verify_keccak(floors, text)
        for profile in ("choice", "cached"):
            for module in ("P128KeccakGkrModule", "Burst", "Trial"):
                hits = floors[profile][module]["jumpiSuccessors"]
                hits[0] -= 1
                with self.subTest(profile=profile, module=module), self.assertRaises(ValueError):
                    verify_keccak(floors, text)
                hits[0] += 1

    def test_route_and_cost_drift(self):
        path = ROOT / "research/indexed"
        text = (path / "README.md").read_text(encoding="utf-8")
        profiles = {k: json.loads((path / f"{k}.json").read_bytes()) for k in ("choice", "cached")}
        verify_routes(profiles, text)
        for before in ("5,451,583", "11,811,275", "32,052,138", "288, 304"):
            with self.subTest(before=before), self.assertRaises(ValueError):
                verify_routes(profiles, text.replace(before, "0"))
        profiles["choice"]["tests"]["jump"]["steps"].pop()
        with self.assertRaises(ValueError):
            verify_routes(profiles, text)
