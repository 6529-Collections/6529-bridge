"""Generation, cadence and publication checks without an RPC endpoint."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from . import compact_delivery as delivery
from .compact import hx


class Progress(TestCase):
    def test_publication_guard_and_changed_generation(self):
        with TemporaryDirectory() as d:
            folder = Path(d)
            with self.assertRaises(delivery.Updating):
                delivery.published(folder)
            token = b'{"publication":1}'
            (folder / "tip.json").write_bytes(token)
            delivery.unchanged(folder, token)
            marker = folder / "publishing"
            marker.touch()
            with self.assertRaises(delivery.Updating):
                delivery.unchanged(folder, token)
            marker.unlink()
            (folder / "tip.json").write_bytes(b'{"publication":2}')
            with self.assertRaises(delivery.Updating):
                delivery.unchanged(folder, token)

    def test_spacing_yields_to_handover_without_a_duplicate(self):
        self.assertFalse(delivery.due(1, 0, 4, False))
        self.assertTrue(delivery.due(2, 0, 4, False))
        self.assertFalse(delivery.due(328, 327, 4, False))
        self.assertTrue(delivery.due(330, 327, 4, True))
        self.assertFalse(delivery.due(330, 330, 4, True))
        self.assertTrue(delivery.due(334, 330, 4, False))

    @patch.object(delivery, "unchanged")
    @patch.object(delivery, "validate")
    @patch.object(delivery, "Builder")
    def test_new_generation_discards_tentative_rows_and_shares_no_lists(self, make, *_):
        old = SimpleNamespace(records={2: "r"}, count=16, levels=[[b"leaf"]],
                              cache={16: "old", 17: "unfinalized"})
        tip = dict(publication=4, branch=1, finalizedHeight=16)
        new = make.return_value
        new.records, new.cache = {2: "r"}, {17: "replaced"}
        args = Path("."), json.dumps(tip), b"pin", b"days", 30000
        earlier = dict(tip, publication=3, branch=0)
        delivery.load_builder(*args, (earlier, old))
        self.assertEqual(new.cache, {16: "old", 17: "replaced"})
        self.assertEqual(new.levels, old.levels)
        new.levels[0].append(b"extra")
        self.assertNotEqual(new.levels, old.levels)
        for change in (dict(publication=4), dict(branch=2), dict(finalizedHeight=17)):
            with self.assertRaisesRegex(ValueError, "replaced finalized"):
                delivery.load_builder(*args, ({**earlier, **change}, old))
        new.records[2] = "other"
        with self.assertRaisesRegex(ValueError, "replaced finalized"):
            delivery.load_builder(*args, (earlier, old))

    def test_missing_later_evidence_or_unfinalized_selected_record(self):
        r = dict(epoch=6, height=48, seenAtHeight=64)
        t = dict(height=72, finalizedHeight=48, slot=72)
        for change in (dict(height=63), dict(finalizedHeight=47), dict(slot=71)):
            with self.assertRaisesRegex(ValueError, "premature"):
                delivery.screen(None, {**t, **change}, r)

    def test_missing_claim_is_separate_from_bad_or_stale_claim(self):
        read = Mock()
        p = b"retained"
        b = SimpleNamespace(records={2: dict(height=16, recordSha256=sha256(p).hexdigest(), root=hx(bytes(32)))})
        with TemporaryDirectory() as d:
            file = Path(d) / "2.json"

            def see():
                return delivery.observation(read, file.parent, None, bytes(20), b, 2)
            self.assertEqual(see()["status"], "missing-sample")
            file.write_text(json.dumps(dict(record=hx(b"other"), proofs=[])))
            with self.assertRaisesRegex(ValueError, "changed claim"):
                see()
            item = dict(record=hx(p), proofs=[])
            file.write_text(json.dumps(item))
            self.assertEqual(see()["status"], "no-applied-cycle")
            item["proofs"].append(dict(key="0x0001", member=True))
            file.write_text(json.dumps(item))
            self.assertEqual(see()["status"], "no-day-opening")
            read.view.assert_not_called()
            item["proofs"].append(dict(key="0x0d030000510a", member=True))
            file.write_text(json.dumps(item))
            read.view.return_value = dict(height=17, epoch=2)
            with self.assertRaisesRegex(ValueError, "different TDH record"):
                see()
            read.view.return_value = dict(height=16, epoch=2, walletTDH=0, recordSha256=hx(bytes(32)))
            with self.assertRaisesRegex(ValueError, "different TDH record"):
                see()
            read.view.return_value["recordSha256"] = sha256(p).hexdigest()
            self.assertEqual(see()["status"], "verified")
