"""Local checks of link selection. No RPC, transactions or signatures."""

from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from eth_abi import decode, encode
from eth_hash.auto import keccak

from . import compact_walk as walk
from . import native_relay as wire
from .compact import LINK, PACKAGE, hx
from .turn_refusal import LAYOUT

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures/r19"


def item(e, prior=()):
    return dict(epoch=e, day=walk.FIRST + e // 36, priorDays=prior)


def roster(day, rows):
    entries = [dict(keyId=hx(key), weight=weight, active=active, first=first)
               for _, active, first, key, _, _, weight in rows]
    return dict(day=day, root="fixture", entries=entries, w=sum(r["weight"] for r in entries),
                x=sum(r["weight"] for r in entries if r["active"]), f=sum(r["weight"] for r in entries if r["first"]))


class Selection(TestCase):
    def test_sparse_walk_keeps_every_required_day(self):
        anchor = dict(epoch=36, days=[20747])
        candidates = {e: item(e) for e in range(37, 375) if e % 36 <= 33}
        expected = [69, 105, 141, 177, 213, 249, 285, 321, 357, 370]
        path, days, excluded = walk.select(anchor, 370, candidates, True)
        self.assertEqual(path, expected)
        self.assertEqual(days, set(range(20747, 20757)))
        self.assertFalse(excluded)
        all_links, _, _ = walk.select(anchor, 370, candidates, False)
        self.assertEqual(all_links, [e for e in candidates if e <= 370])

    def test_missing_handover_never_restarts_at_the_next_day(self):
        anchor = dict(epoch=0, days=[20746])
        candidates = {e: item(e) for e in [2, 9, 39, 69, 105]}
        path, days, _ = walk.select(anchor, 105, candidates, False)
        self.assertEqual(path, [2, 9])
        self.assertEqual(days, {20746})
        path, _, _ = walk.select(anchor, 105, candidates, True)
        self.assertEqual(path, [9])

    def test_skipped_epochs_within_an_authorized_day(self):
        candidates = {e: item(e) for e in (2, 3, 6, 9, 33, 36, 38)}
        anchor = dict(epoch=3, days=[20746])
        self.assertEqual(walk.select(anchor, 36, candidates, False)[0], [6, 9, 33, 36])
        self.assertEqual(walk.select(anchor, 36, candidates, True)[0], [33, 36])
        self.assertEqual(walk.select(anchor, 33, candidates, True)[0], [33])

    def test_separate_anchor_has_no_implicitly_installed_old_list(self):
        candidates = {74: item(74, [20747, 20748]), 77: item(77, [20748])}
        path, _, excluded = walk.select(dict(epoch=72, days=[20748]), 77, candidates, False)
        self.assertEqual(path, [77])
        self.assertEqual(excluded, {74: "prior-roster-not-installed"})

    def test_actual_membership_change_and_proposer_window(self):
        _, anchor, payload = decode(PACKAGE, (FIXTURES / "compact/turn.abi").read_bytes())
        (links,) = decode([LINK + "[]"], payload)
        first, second = links
        self.assertEqual(anchor[1][2], 2139)
        self.assertEqual([x[0][1][2] for x in links], [2211, 2251])
        eligible = {}
        for link in links:
            e = link[0][1][4]
            eligible[e] = item(e, walk.prior_days(e + 2, link[5]))
        self.assertEqual(eligible[290]["priorDays"], [20753, 20754])
        self.assertEqual(walk.select(dict(epoch=276, days=[20753]), 290, eligible, True)[0], [285, 290])
        delta = walk.membership(roster(20753, first[3]), roster(20754, first[4]))
        self.assertEqual([delta[k]["entries"] for k in ("before", "after")], [6, 5])
        self.assertEqual([delta[k]["minimum"] for k in ("before", "after")], [74711, 82323])
        self.assertEqual((delta["removed"][0]["weight"], delta["removed"][0]["active"]), (16487, False))
        self.assertEqual((delta["reweighted"], delta["added"]), (5, []))
        self.assertFalse(second[3] or second[4])
        with self.assertRaisesRegex(ValueError, "participation opening"):
            walk.prior_days(292, [*second[5][:-1], bytes(514)])

    def test_announcement_alone_does_not_cover_first_change(self):
        _, _, _, frames = decode(LAYOUT, (FIXTURES / "native/turn-refusal.abi").read_bytes())
        rows = {}
        for h, frame in enumerate(frames, 1):
            state = hx(encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), frame[1]]))
            rows[h] = dict(height=h, slot=int.from_bytes(frame[0][44:52], "big"), state=state)
        # The separately recorded observations are report inputs, not
        # inferred from this fixture's announcement or its roster.
        rows[247]["finalizedEpoch"] = 32
        records = {32: dict(slot=256), 34: dict(slot=272, seenAtHeight=255, seenAtSlot=296)}
        b = SimpleNamespace(row=rows.__getitem__, records=records, slot_ms=walk.DEFAULT_MS)
        stop = walk.seam(b, 20747, {36: rows[247]}, {})
        self.assertEqual((stop["firstHeight"], stop["firstSlot"]), (247, 288))
        self.assertEqual((stop["neededEpoch"], stop["reason"]), (33, "missing-native-record"))
        self.assertEqual((stop["announcement"]["height"], stop["announcement"]["slot"]), (230, 264))
        self.assertEqual((stop["observedSlot"], stop["laterObservation"]["seenAtSlot"]), (256, 296))


class Coverage(TestCase):
    def setUp(self):
        self.record = dict(epoch=2, slot=16, height=16, root="E", seenAtHeight=32)
        self.rows = {
            16: dict(day=20746),
            31: dict(epoch=3, bits=1, justifiedEpoch=2, justifiedRoot="E", prevTargetWeight=5, currTargetWeight=5),
            32: dict(day=20746, height=32, root="T", justifiedEpoch=3, justifiedRoot="J", currTargetWeight=0),
            39: dict(currTargetWeight=5),
            40: dict(day=20746, height=40, justifiedEpoch=4, justifiedRoot="T", finalizedEpoch=3, finalizedRoot="J"),
        }
        self.b = SimpleNamespace(row=self.rows.__getitem__, lists={20746: dict(w=6, x=6, f=0)},
                                 records={2: self.record}, slot_ms=walk.DEFAULT_MS)
        self.first = {4: self.rows[32], 5: self.rows[40]}
        self.exact = self.first.copy()

    def reason(self):
        return walk.refusal(self.b, self.record, self.first, self.exact)

    def test_distinct_missing_start_and_day_reasons(self):
        self.assertIsNone(self.reason())
        self.exact.pop(5)
        self.assertEqual(self.reason(), "skipped-terminal-start")
        self.first.pop(5)
        self.assertEqual(self.reason(), "missing-terminal-epoch")
        self.rows[32]["day"] += 1
        self.assertEqual(self.reason(), "crossed-roster-day")
        self.exact.pop(4)
        self.assertEqual(self.reason(), "skipped-target-start")
        self.record["slot"] -= 1
        self.assertEqual(self.reason(), "skipped-selected-start")

    def test_source_observations_and_weight_checks_are_separate(self):
        for height, field, value, expected in (
            (31, "bits", 0, "missing-source-justification"),
            (31, "prevTargetWeight", 4, "insufficient-parent-weight"),
            (31, "currTargetWeight", 4, "insufficient-parent-weight"),
            (32, "currTargetWeight", 1, "unsupported-target-start"),
            (39, "currTargetWeight", 4, "insufficient-target-weight"),
            (40, "justifiedRoot", "elsewhere", "missing-terminal-justification"),
            (40, "finalizedEpoch", 2, "other-terminal-step"),
        ):
            with self.subTest(height=height, field=field), patch.dict(self.rows[height], {field: value}):
                self.assertEqual(self.reason(), expected)
        self.record["seenAtHeight"] = 33
        self.assertEqual(self.reason(), "other-finalization-step")

    def test_openings_cannot_be_substituted_by_a_weight_report(self):
        for error, expected in ((FileNotFoundError(), "missing-opening"), (KeyError("0x0c1a"), "missing-opening-key"),
                                (ValueError("unsupported vote timing"), "builder: unsupported vote timing")):
            self.b.link = Mock(side_effect=error)
            self.assertEqual(walk.screen(self.b, self.first, self.exact), ({}, {2: expected}))
        self.b.link = Mock(side_effect=KeyError("network"))
        with self.assertRaises(KeyError):
            walk.screen(self.b, self.first, self.exact)


def stock_item(e, prior=()):
    return dict(epoch=e, day=walk.FIRST + e // 360, priorDays=prior)


def participation(t, positive):
    """Only the v1 opening header and presence byte used by the offline prefilter."""
    proofs = [b""] * 9
    for k in range(t - 7, t - 2):
        key = bytes.fromhex("0c19") + k.to_bytes(8, "big")
        proofs.append(bytes.fromhex("411400010001") + bytes(493) + len(key).to_bytes(4, "big")
                      + key + bytes([int(k in positive)]))
    return proofs


def stock_builder(e):
    """Synthetic complete E, P, T, H metadata with one in-memory builder result."""
    t = e + 2
    day = walk.FIRST + e // 360
    next_day = walk.FIRST + (t + 1) // 360
    current, upcoming = bytes([1]) * 32, bytes([2]) * 32
    record = dict(epoch=e, height=8 * e, slot=8 * e, root="E", seenAtHeight=8 * t)
    target = dict(day=day, height=8 * t, root="T", justifiedEpoch=t - 1, justifiedRoot="P", currTargetWeight=0)
    head = dict(day=next_day, height=8 * (t + 1), justifiedEpoch=t, justifiedRoot="T",
                finalizedEpoch=t - 1, finalizedRoot="P")
    rows = {
        8 * e: dict(day=day),
        8 * t - 1: dict(epoch=t - 1, bits=1, justifiedEpoch=e, justifiedRoot="E",
                        prevTargetWeight=5, currTargetWeight=5),
        8 * t: target,
        8 * t + 7: dict(currTargetWeight=5),
        8 * (t + 1): head,
    }
    lists = {d: dict(day=d, root=hx(key), entries=[], w=6, x=6, f=0)
             for d, key in ((day, current), (day + 1, upcoming))}

    def point(root):
        return None, [None] * 11 + [root, upcoming, (day + 1 - walk.FIRST) * 2880]

    suffix = [point(current), point(current if day == next_day else upcoming)]
    link = Mock(return_value=(point(current), point(current), None, [], [], [b""] * 9, suffix))
    builder = SimpleNamespace(row=rows.__getitem__, lists=lists, records={e: record}, slot_ms=30_000, link=link)
    return builder, {t: target, t + 1: head}


class StockClock(TestCase):
    def test_old_and_stock_handover_windows(self):
        for ms, slots, first, last in ((300_000, 288, 33, 33), (30_000, 2880, 330, 357)):
            timing = walk.clock(ms)
            self.assertEqual((timing.slots, timing.fix), (slots, first * 8))
            self.assertEqual([e for e in range(timing.epochs) if timing.handover(e)], list(range(first, last + 1)))
        for ms in (0, 3000, 30000.0):
            with self.assertRaisesRegex(ValueError, "unsupported native clock"):
                walk.clock(ms)

    def test_all_twenty_eight_old_day_positions_can_carry_authority(self):
        for e in range(330, 358):
            with self.subTest(e=e):
                b, exact = stock_builder(e)
                eligible, refused = walk.screen(b, exact, exact)
                self.assertEqual(refused, {})
                self.assertEqual(eligible[e]["slot"], e * 8)
                b.link.assert_called_once_with(0, e, set())

    def test_requires_observation_and_consistent_announcement(self):
        b, exact = stock_builder(342)
        b.records[342]["seenAtHeight"] += 1
        self.assertEqual(walk.screen(b, exact, exact), ({}, {342: "other-finalization-step"}))
        b.link.assert_not_called()
        b.records[342]["seenAtHeight"] -= 1
        b.link.return_value[1][1][13] = 288
        self.assertEqual(walk.screen(b, exact, exact)[1][342], "builder: inconsistent roster announcement")
        del b.lists[20747]
        self.assertEqual(walk.screen(b, exact, exact)[1][342], "missing-successor-roster")

    def test_sparse_rollover_uses_actual_provable_epoch_once(self):
        anchor = dict(epoch=0, days=[20746])
        candidates = {e: stock_item(e) for e in (30, 329, 333, 335, 357, 360, 699, 700, 722)}
        candidates[722]["priorDays"] = [20747]
        full, days, _ = walk.select(anchor, 722, candidates, False, 30_000)
        self.assertEqual(full, list(candidates))
        self.assertEqual(days, {20746, 20747, 20748})
        self.assertEqual(walk.select(anchor, 722, candidates, True, 30_000)[0], [333, 699, 722])
        self.assertEqual(walk.select(anchor, 335, candidates, True, 30_000)[0], [335])
        for e in (333, 335, 357):
            del candidates[e]
        path, days, _ = walk.select(anchor, 722, candidates, True, 30_000)
        self.assertEqual((path, days), ([329], {20746}))

    def test_first_rule_three_openings_are_keyed_by_duty_day(self):
        self.assertEqual(walk.prior_days(719, [b""] * 9, 30_000), [])
        self.assertEqual(walk.prior_days(720, participation(720, {713}), 30_000), [20747])
        self.assertEqual(walk.prior_days(724, participation(724, {719, 720}), 30_000), [20747, 20748])
        self.assertEqual(walk.prior_days(724, participation(724, {720}), 30_000), [20748])
        self.assertEqual(walk.prior_days(724, participation(724, set()), 30_000), [])
        with self.assertRaises(ValueError):
            walk.prior_days(720, [b""] * 9, 30_000)
        with self.assertRaisesRegex(ValueError, "participation opening"):
            walk.prior_days(724, participation(723, set()), 30_000)

    def test_anchor_successor_is_authorized_but_old_list_is_not_installed(self):
        anchor = dict(epoch=693, days=[20747, 20748])
        candidates = {720: stock_item(720, [20747]), 724: stock_item(724, [20747, 20748]),
                      725: stock_item(725, [20748])}
        path, _, excluded = walk.select(anchor, 725, candidates, True, 30_000)
        self.assertEqual(path, [725])
        self.assertEqual(excluded, {720: "prior-roster-not-installed", 724: "prior-roster-not-installed"})
        candidates[697] = stock_item(697)
        path, _, excluded = walk.select(anchor, 724, candidates, True, 30_000)
        self.assertEqual(path, [697, 724])
        self.assertFalse(excluded)

    def test_blocked_seam_reports_all_missed_epochs_and_actual_first_slot(self):
        states = {"old": [None] * 12 + [bytes(32), 0], "new": [None] * 12 + [bytes([7]) * 32, 2880]}
        rows = {1: dict(height=1, slot=2639, state="old"), 2: dict(height=2, slot=2643, state="new"),
                3: dict(height=3, slot=2882, finalizedEpoch=329)}
        b = SimpleNamespace(row=rows.__getitem__, records={329: dict(slot=2632)}, slot_ms=30_000)
        with patch.object(wire, "state", side_effect=states.__getitem__):
            seam = walk.seam(b, 20747, {360: rows[3]}, {337: "skipped-target-start"})
        self.assertEqual((seam["slot"], seam["firstSlot"], seam["announcement"]["slot"]), (2880, 2882, 2643))
        self.assertEqual([x["epoch"] for x in seam["attempts"]], list(range(330, 358)))
        self.assertEqual(seam["attempts"][7]["reason"], "skipped-target-start")

    def test_stock_report_tracks_first_transition_and_anchor_continuity(self):
        epochs = [333, 334, 361]
        eligible = {e: dict(stock_item(e), height=e * 8 - 3, root=f"root{e}") for e in epochs}
        b, _ = stock_builder(333)
        b.profile = dict(name="stock")
        b.records = eligible
        b.start = ()
        anchor_fields = [None] * 14
        anchor_fields[4], anchor_fields[11:14] = 0, [bytes([1]) * 32, bytes(32), 0]
        b.anchor = Mock(return_value=(None, anchor_fields))
        starts = []

        def make(old, selected, installed):
            starts.append(old)
            e, = selected
            return b"link", eligible[e]["height"]

        b.make = make
        meta = dict(genesis="root0", head="head", height=2911, slot=2912, network="network", historySha256="test")
        with patch.object(walk, "index_export", return_value=(meta, {}, {})), \
                patch.object(walk, "screen", return_value=(eligible, {330: "skipped-target-start"})), \
                patch.object(wire, "pin", return_value=bytes(32)):
            report = walk.report(b, through=361)
        b.anchor.assert_called_once_with(0)
        self.assertEqual(starts, [0, eligible[333]["height"], eligible[334]["height"]])
        self.assertEqual(report["epochs"], epochs)
        self.assertEqual(report["slotMs"], 30_000)
        self.assertEqual(report["handoverCount"], 1)
        self.assertEqual(report["handovers"][0]["epoch"], 333)
        self.assertEqual(report["handovers"][0]["effectiveSlot"], 2880)
        self.assertEqual(report["refusals"][330], "skipped-target-start")

    def test_cli_requires_explicit_clock_opt_in(self):
        for options, expected in (([], 300_000), (["--slot-ms", "30000"], 30_000)):
            with patch("sys.argv", ["walk", "export", "openings", *options]), \
                    patch.object(walk, "Builder") as builder, patch.object(walk, "report", return_value={}), \
                    patch("builtins.print"):
                walk.main()
            builder.assert_called_once_with(Path("export"), Path("openings"), slot_ms=expected)
