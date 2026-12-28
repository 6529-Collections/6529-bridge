"""Synthetic metadata tests. No signed inputs or network required."""

from types import SimpleNamespace
from unittest import TestCase

from eth_abi import encode
from eth_hash.auto import keccak

from reader.votes import Seat, native_roster_root
from tools.r19 import native_relay as wire
from tools.r19.compact import hx, tag, word

from .select import ANNUAL_RELEASE, DAY, EPOCHS, FIRST, FIX, MS, ZERO, plan, terminal


def roster(day, keys):
    entries = []
    for key in keys:
        pub = bytes([key]) * 48
        entries.append(
            Seat(tag("KeyId", word(4), keccak(pub)), word(key), pub, 1, False, True)
        )
    entries.sort(key=lambda e: e.key)
    return {
        "root": hx(native_roster_root(entries, day)),
        "day": day,
        "w": len(keys),
        "x": len(keys),
        "f": 0,
        "entries": [
            {
                "keyId": hx(e.key),
                "account": hx(e.account),
                "pubkey": hx(e.public),
                "active": True,
                "first": False,
                "weight": 1,
                "uncompressed": hx(bytes(96)),
            }
            for e in entries
        ],
    }


def synthetic(days=1, late=True, miss=0, swap=False, early=False):
    """Two active keys. The missing T-1 start carries E as its checkpoint."""
    rows, records = {}, {}
    lists = {
        d: roster(d, (1, 3 if swap and d > FIRST else 2))
        for d in range(FIRST, FIRST + days + 1)
    }
    schedule = tuple(word(i + 1) for i in range(18))
    for i in range(days):
        day, e = (
            FIRST + i,
            EPOCHS * i + (0 if i > 0 and i == days - 1 and early else FIX // 8),
        )
        t = e + 2
        keys = [entry["keyId"] for entry in lists[day]["entries"]]
        version = min(i + 1, 18)
        base = len(rows)
        for j, delta in enumerate((0, 15, 16, 23, 24 + miss, 32), 1):
            height, slot = base + j, 8 * e + delta
            time = FIRST * wire.DAY_MS + slot * MS
            next_roster = (
                (bytes.fromhex(lists[day + 1]["root"][2:]), (i + 1) * DAY)
                if slot % DAY >= FIX
                else (ZERO, 0)
            )
            fields = (
                word(7),
                version,
                height,
                time,
                slot // 8,
                *(ZERO,) * 6,
                bytes.fromhex(lists[day]["root"][2:]),
                *next_roster,
                ZERO,
                ZERO,
                schedule[version - 1],
            )
            state = encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), fields])
            row = {
                "day": day,
                "network": hx(word(7)),
                "state": hx(state),
                "stateCommitment": hx(keccak(state)),
                "rule": version,
                "height": height,
                "slot": slot,
                "timeMs": time,
                "epoch": slot // 8,
                "parent": hx(word(height - 1)),
                "root": hx(word(height)),
                "votes": [],
                "first": [],
                "counts": [],
                "bits": 15,
                "finalizedEpoch": e,
                "finalizedRoot": hx(word(base + 1)),
                "prevJustifiedEpoch": e,
                "prevJustifiedRoot": hx(word(base + 1)),
                "justifiedEpoch": e + 1,
                "justifiedRoot": hx(word(base + 1)),
                "prevTargetWeight": 2,
                "currTargetWeight": 0,
            }
            rows[height] = row
            if j == 2:
                row.update(
                    prevJustifiedEpoch=e - 1,
                    prevJustifiedRoot=hx(ZERO),
                    finalizedEpoch=e - 1,
                    finalizedRoot=hx(ZERO),
                    justifiedEpoch=e,
                    justifiedRoot=hx(word(base + 1)),
                    currTargetWeight=2,
                )
                row["first"] = [
                    {"keyId": k, "slot": epoch * 8 + 1}
                    for k in keys
                    for epoch in (e, e + 1)
                ]
            if j in (4, 5):
                indices = ([0] if late else [0, 1]) if j == 4 else ([1] if late else [])
                for pos in indices:
                    duty = t * 8 + 1 + pos
                    row["votes"].append(
                        {
                            "slot": duty,
                            "day": day,
                            "targetEpoch": t,
                            "targetRoot": hx(word(base + 3)),
                            "sourceEpoch": e + 1,
                            "sourceRoot": hx(word(base + 1)),
                            "counts": [1],
                            "committeeIndices": [pos],
                            "keyIndices": [pos],
                            "keyIds": [keys[pos]],
                            "rosterRoot": lists[day]["root"],
                        }
                    )
                    row["first"].append(
                        {
                            "index": pos,
                            "slot": duty,
                            "keyId": keys[pos],
                            "weight": 1,
                            "w": 1,
                        }
                    )
                    row["counts"].append(
                        {
                            "target": "Current" if j == 4 else "Previous",
                            "weight": 1,
                            "keyId": keys[pos],
                        }
                    )
                if j == 4:
                    row["currTargetWeight"] = len(indices)
            if j >= 5:
                row.update(
                    prevJustifiedEpoch=e + 1,
                    prevJustifiedRoot=hx(word(base + 1)),
                    bits=14 if late else 15,
                )
                if j == 6 or not late:
                    row.update(
                        justifiedEpoch=t,
                        justifiedRoot=hx(word(base + 3)),
                        finalizedEpoch=e + 1,
                        finalizedRoot=hx(word(base + 1)),
                    )
                if j == 6:
                    row["prevTargetWeight"] = 0
        records[e] = {
            "height": base + 1,
            "slot": e * 8,
            "epoch": e,
            "root": hx(word(base + 1)),
            "seenAtHeight": base + 3,
            "seenAtSlot": t * 8,
        }
    return SimpleNamespace(
        start=(
            None,
            None,
            None,
            ANNUAL_RELEASE,
            schedule,
            None,
            fields[:11] + (bytes.fromhex(lists[FIRST]["root"][2:]),),
        ),
        day_limit=366,
        terminal_limit=367,
        slot_ms=MS,
        records=records,
        lists=lists,
        limit=len(rows),
        row=rows.__getitem__,
    )


class Selection(TestCase):
    def test_first_sufficient_transition(self):
        for delayed, steps in ((False, [2]), (True, [1, 2])):
            item = plan(synthetic(late=delayed, miss=1), 1)["handover"][0]
            self.assertEqual([s["weight"] for s in item["steps"]], steps)
            self.assertEqual(item["support"], 6 if delayed else 5)
            self.assertEqual(item["participants"], 3)
            self.assertEqual(item["boundaries"], [3, 5, 6] if delayed else [3, 5])

    def test_no_bridge_across_missing_day(self):
        for i in range(3):
            for missing in ("roster", "record"):
                b = synthetic(3)
                if missing == "roster":
                    del b.lists[FIRST + i]
                else:
                    del b.records[i * EPOCHS + FIX // 8]
                r = plan(b, 3)
                self.assertEqual(len(r["handover"]), i)
                self.assertEqual(r["stop"]["day"], FIRST + i)
                self.assertEqual(
                    r["stop"]["reason"],
                    "missing-roster"
                    if missing == "roster"
                    else "missing-finalized-record",
                )

    def test_native_delay_and_skipped_starts(self):
        for field, delta, reason in (
            ("seenAtSlot", 24, "outside-realization-range"),
            ("seenAtSlot", 1, "skipped-target-start"),
            ("slot", -1, "skipped-selected-start"),
        ):
            b = synthetic(2)
            b.records[330][field] += delta
            r = plan(b, 2)
            self.assertEqual(r["refusals"][0]["result"], reason)
            self.assertEqual(r["stop"]["day"], FIRST)
            self.assertFalse(r["handover"])

    def test_closed_prefix_and_roster_day(self):
        b = synthetic()
        b.limit = 5
        self.assertEqual(plan(b, 1)["refusals"][0]["result"], "end-of-prefix")
        b = synthetic()
        b.row(6)["day"] += 1
        self.assertEqual(plan(b, 1)["refusals"][0]["result"], "cross-day-support")

    def test_key_change_and_rule_eighteen(self):
        b = synthetic(19, swap=True)
        result = plan(b, 19)
        self.assertIsNone(result["stop"])
        self.assertEqual(len(result["changes"]), 1)
        self.assertEqual(len(result["changes"][0]["added"]), 1)
        self.assertEqual(len(result["changes"][0]["removed"]), 1)
        b.day_limit = 18
        b.start = (*b.start[:3], wire.STOCK_RELEASE, *b.start[4:])
        self.assertEqual(plan(b, 19)["stop"]["reason"], "outside-calendar")

    def test_commitment_and_vote_mismatch(self):
        b = synthetic()
        b.lists[FIRST + 1]["root"] = hx(word(3))
        with self.assertRaisesRegex(ValueError, "conflicting announced successor"):
            plan(b, 1)
        b = synthetic()
        b.row(5)["votes"][0]["keyIds"] = [hx(ZERO)]
        with self.assertRaisesRegex(ValueError, "wrong signer"):
            plan(b, 1)
        b = synthetic()
        b.row(4)["currTargetWeight"] = 2
        with self.assertRaisesRegex(ValueError, "different native result"):
            plan(b, 1)

    def test_terminal_requires_unchanged_connected_route(self):
        b = synthetic(2, early=True)
        path = plan(b, 1)
        item = terminal(b, path)
        self.assertEqual(item["elapsedMs"], wire.DAY_MS)
        self.assertEqual(item["afterDayStartMs"], 0)
        self.assertEqual(item, terminal(b, path, epoch=360))
        self.assertEqual(item, terminal(b, path, height=7))
        for requested in ({"epoch": 361}, {"height": 8}, {"height": 7, "epoch": 362}):
            with self.assertRaisesRegex(ValueError, "no terminal match"):
                terminal(b, path, **requested)
        path["handover"][0]["next"] = hx(word(99))
        with self.assertRaisesRegex(ValueError, "unconnected"):
            terminal(b, path)

    def test_annual_boundaries_by_elapsed_native_time(self):
        for days in (365, 366):
            b = synthetic(days + 1, early=True, swap=True)
            path = plan(b, days)
            result = terminal(b, path, epoch=days * 360)
            self.assertEqual(len(path["handover"]), days)
            self.assertEqual(
                (result["elapsedMs"], result["afterDayStartMs"]), (days * 86_400_000, 0)
            )

    def test_missing_support_epoch_and_target_weight(self):
        b = synthetic()
        self.assertEqual(
            plan(synthetic(miss=8), 1)["refusals"][0]["result"], "missing-support-epoch"
        )
        b.row(5)["slot"] += 8
        b.row(5)["epoch"] += 1
        with self.assertRaisesRegex(ValueError, "clock"):
            plan(b, 1)
        b = synthetic()
        b.row(5).update(first=[], counts=[], votes=[], prevTargetWeight=1)
        b.row(6).update(
            bits=12, finalizedEpoch=330, justifiedEpoch=331, justifiedRoot=hx(word(1))
        )
        reason = plan(b, 1)["refusals"][0]
        self.assertEqual(reason["result"], "insufficient-target-weight")
        self.assertEqual([s["weight"] for s in reason["steps"]], [1, 1])
