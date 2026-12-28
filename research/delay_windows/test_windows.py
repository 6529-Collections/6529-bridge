"""Small hand-built row projections. No private history or RPC is needed."""

from unittest import TestCase

from .archive import FIRST_DAY, History, ZERO
from .measure import compare_receipt, measure, thresholds, timeline
from .policies import DELAYED, V1, candidates, enough


def scenario(e=2, *, late=False, skip=0):
    # One late candidate with 4 current first inclusions and a fifth in H1,
    # or an on-time candidate with 5 before H1. Each first entry carries w=1.
    entries = [dict(keyId=str(i), weight=1, active=True, first=False) for i in range(6)]
    roster = dict(w=6, x=6, f=0, entries=entries)
    rosters = {FIRST_DAY:dict(roster,root="a"), FIRST_DAY+1:dict(roster,root="b")}
    slots = [0,8,15,16,22,24+skip,30,32]
    rows, first = {}, {}
    for i, delta in enumerate(slots, 1):
        slot = 8*e + delta
        announce = slot >= 2640 and slot < 2880
        block = dict(slot=slot, epoch=slot//8, height=i, day=FIRST_DAY+slot//2880,
                     root=f"h{i}", next="b" if announce else ZERO, effective=2880 if announce else 0,
                     votes=[], first=[], bits=15, finalizedEpoch=e, finalizedRoot="h1",
                     justifiedEpoch=e+1, justifiedRoot="h2", prevTargetWeight=5, currTargetWeight=0)
        rows[i] = block
        first.setdefault(block["epoch"], block)
    rows[3].update(justifiedEpoch=e, justifiedRoot="h1", finalizedEpoch=e-1, currTargetWeight=5)
    rows[5]["currTargetWeight"] = 4 if late else 5
    rows[6].update(justifiedEpoch=e+2, justifiedRoot="h4", finalizedEpoch=e+1, finalizedRoot="h2")
    rows[8].update(justifiedEpoch=e+3, justifiedRoot="h6")
    for index in range(5):
        inclusion = rows[6 if late and index == 4 else 5]
        inclusion["first"].append(dict(index=index, slot=8*e+17+index, keyId=str(index), w=1))
    records = {e:dict(epoch=e, slot=e*8, height=1, root="h1", seenAtHeight=4, seenAtSlot=e*8+16)}
    return History(rows,first,records,rosters,{})


class Windows(TestCase):
    def test_strict_threshold(self):
        day = dict(w=6, x=6, f=0)
        self.assertFalse(enough(4,day))
        self.assertTrue(enough(5,day))
        self.assertFalse(enough(7,day))
        self.assertFalse(enough(3,dict(w=10,x=4,f=1)))

    def test_first_inclusion_on_transition_not_counted_early(self):
        history = scenario(late=True)
        self.assertEqual(candidates(history,V1)[0]["result"], "insufficient-target-weight")
        row = candidates(history,DELAYED)[0]
        self.assertEqual([step["weight"] for step in row["steps"]], [4,5])
        self.assertTrue(row["immediatelySuperseded"])
        self.assertEqual(row["supportSlot"],48)
        history.rows[7]["prevTargetWeight"] = 4
        self.assertEqual(candidates(history,DELAYED)[0]["result"], "insufficient-target-weight")

    def test_gap_and_exact_start(self):
        history = scenario(skip=1)
        self.assertEqual(candidates(history,V1)[0]["result"], "skipped-terminal-start")
        self.assertEqual(candidates(history,DELAYED)[0]["supportSlot"],41)
        history.rows[4]["slot"] += 1
        self.assertEqual(candidates(history,DELAYED)[0]["result"], "skipped-target-start")
        history.rows[1]["slot"] -= 1
        self.assertEqual(candidates(history,DELAYED)[0]["result"], "skipped-selected-start")

    def test_handover_and_cross_day(self):
        h = scenario(357)
        self.assertEqual(candidates(h,V1)[0]["authorizesDay"], FIRST_DAY+1)
        self.assertEqual(candidates(h,DELAYED)[0]["result"], "cross-day-support")
        for policy in (V1, DELAYED):
            r = candidates(scenario(360),policy)[0]
            self.assertEqual(r["local"],"eligible")
            self.assertEqual(r["result"],"prior-day-not-reachable")

    def test_earlier_supported_record_can_authorize_the_new_day(self):
        h = scenario(350)
        next_day = scenario(360)
        for i,b in next_day.rows.items():
            b["height"] += 8
            h.rows[i+8] = b
        h.first.update(next_day.first)
        next_day.records[360].update(height=9, seenAtHeight=12)
        h.records.update(next_day.records)
        for policy in (V1, DELAYED):
            early, later = candidates(h, policy)
            self.assertEqual(early["authorizesDay"], FIRST_DAY+1)
            self.assertEqual(later["result"], "eligible")
        h.rows[1]["next"] = "different"
        early, later = candidates(h, DELAYED)
        self.assertEqual(early["result"], "different-successor")
        self.assertEqual(later["result"], "prior-day-not-reachable")

    def test_actual_slot_not_eight_times_epoch(self):
        row = dict(epoch=90, slot=720, supportSlot=768)
        current = dict(epoch=92, slot=735, seenAtSlot=760)
        t = thresholds(row,current,771,51)
        self.assertEqual((t["lagEpochs"],t["lagSlots"],t["failed"]), (2,15,[]))
        self.assertEqual(thresholds(row,current,772,51)["failed"], ["selection-age","support-age"])
        current.update(epoch=93,slot=744)
        self.assertFalse(thresholds(row,current,771,51)["failed"])
        current.update(epoch=94,slot=745)
        self.assertEqual(thresholds(row,current,771,51)["failed"], ["durable-epochs","durable-time"])

    def test_quiet_censor_and_carry_forward(self):
        normal = scenario()
        samples = timeline(normal)
        r = measure(normal,DELAYED,samples)["records"][0]
        self.assertEqual(samples[41]["event"], "quiet")
        self.assertEqual(samples[41][DELAYED]["status"],"within-bounds")
        self.assertEqual(samples[44][DELAYED]["status"],"stale")
        self.assertIsNone(r["modelHPlus2"]["block"])
        self.assertEqual(r["modelHPlus2"]["observedAt"],32)
        late = scenario(late=True)
        d = measure(late,DELAYED,timeline(late))
        self.assertEqual(d["windows"]["modelHPlus2"]["censored"],1)
        self.assertIsNone(d["records"][0]["modelHPlus2"])
        late.rows.pop(8)
        late.first.pop(6)
        self.assertEqual(candidates(late,DELAYED)[0]["result"], "end-of-prefix")

    def test_receipt_must_be_in_scope(self):
        h = scenario()
        decision = measure(h,DELAYED,timeline(h))
        with self.assertRaisesRegex(ValueError, "eligible"):
            compare_receipt(h,decision,dict(
                bootstrap="0x7a4b5870fdc0db1ec23b5963a2c555a4a08fc63696ade0499c7493b88a708014",
                updates=[dict(epoch=3)], observations=[{}], repeats=[{}]))
