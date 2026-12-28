"""Small checks for the offline receipt reconciliation, independent of Anvil."""

from collections import Counter, defaultdict
from copy import deepcopy
from unittest import TestCase

from .native_audit import Finality, check_slot, check_takeover, day_at, include, minimum, totals, transition

DAY = 20746
ROSTER = dict(day=DAY, root="root", w=1200, x=1200, f=0)
POINTS = {i:dict(root=str(i)) for i in range(3,9)}


class ProtocolClock(TestCase):
    def test_day_fix_and_release_boundaries(self):
        for ms, slots, fix in ((300000, 288, 264), (30000, 2880, 2640)):
            def at(slot, next_slot=0, previous=None, offset=0):
                row = dict(slot=slot, timeMs=DAY*86400000 + slot*ms + offset)
                fields = [None]*12 + [b"x"*32 if next_slot else bytes(32), next_slot]
                check_slot(row, slot-1 if previous is None else previous, fields, slot_ms=ms)

            self.assertEqual(day_at(slots//8-1, slot_ms=ms), DAY)
            self.assertEqual(day_at(slots//8, slot_ms=ms), DAY+1)
            at(fix-1)
            at(fix, slots)
            at(slots-1, slots)
            at(slots, previous=0)
            at(slots+fix, slots*2)
            at(18*slots-1, 18*slots)
            with self.assertRaisesRegex(ValueError, "premature"):
                at(fix-1, slots)
            for wrong in (0, slots-1, slots+1):
                with self.assertRaisesRegex(ValueError, "wrong handover slot"):
                    at(fix, wrong)
            with self.assertRaisesRegex(ValueError, "different source clock"):
                at(18*slots)
            with self.assertRaisesRegex(ValueError, "different source clock"):
                at(slots+1, previous=0)
            with self.assertRaisesRegex(ValueError, "different source clock"):
                at(1, offset=2000-ms)

    def test_stock_cross_day_votes_use_old_list_despite_departure(self):
        members = [dict(keyId=str(i), weight=1, active=True, first=False) for i in range(6)]
        old = dict(day=DAY, root="old", w=6, x=6, f=0, entries=members)
        new = dict(day=DAY+1, root="new", w=5, x=5, f=0, entries=members[1:])
        rosters = {DAY:old, DAY+1:new}
        change = transition(DAY+1, new, totals(old), dict(height=2639, slot=2640, root="fixed"),
                            dict(height=2655, slot=2656), slot_ms=30000)
        self.assertEqual((change["removed"], change["effectiveSlot"]), (["0"], 2880))
        self.assertEqual((minimum(old), minimum(new)), (5, 4))
        # Index 0 remains eligible on the previous target day. Key 5 misses the vote.
        keys = [str(i) for i in range(5)]
        vote = dict(slot=2879, sourceEpoch=358, sourceRoot="358", targetEpoch=359, targetRoot="359",
                    day=DAY, rosterRoot="old", committeeIndices=list(range(6)), counts=[1]*5+[0],
                    keyIndices=list(range(5)), keyIds=keys)
        row = dict(epoch=360, height=2879, slot=2881, day=DAY+1, votes=[vote],
                   first=[dict(slot=2879, keyId=k, index=i, w=1, weight=1) for i,k in enumerate(keys)],
                   counts=[dict(target="Previous", weight=1, keyId=k) for k in keys])
        state = Finality((358,"358"), (359,"359"), (357,"357"), 1, 0, 4)
        targets = {359: dict(root="359"), 360: dict(root="360")}
        seen, counters = defaultdict(set), Counter()
        include(row, state, rosters, targets, seen, counters, slot_ms=30000)
        self.assertEqual((counters["crossDay"], state.prev_weight, totals(old).keys()-seen[359]), (1, 5, {"5"}))
        self.assertEqual(state.step(360, rosters, targets, slot_ms=30000), [4])
        self.assertEqual((state.finalized, state.current), ((359,"359"), (360,"360")))
        below = Finality(prev_weight=4, curr_weight=3)
        below.step(360, rosters, targets, slot_ms=30000)
        self.assertEqual(below.bits, 0)


class Decisions(TestCase):
    def test_strict_weight(self):
        self.assertEqual(minimum(ROSTER),801)
        self.assertEqual(minimum(dict(ROSTER,f=600,x=450)),301)
        self.assertEqual(minimum(dict(ROSTER,x=0)),401)
        self.assertEqual(minimum(dict(ROSTER,w=6,x=6)),5)

    def test_mask_order(self):
        # Native v4 lean/finality.json, epoch/rule-1 and epoch/rules-1-and-3.
        s=Finality((4,"4"),(5,"5"),(3,"3"),6,900,0)
        self.assertEqual(s.step(7,{DAY:ROSTER},POINTS), [1])
        self.assertEqual((s.bits,s.finalized,s.current),(14,(4,"4"),(6,"6")))
        s=Finality((3,"3"),(4,"4"),(2,"2"),6,900,900)
        self.assertEqual(s.step(6,{DAY:ROSTER},POINTS), [1,3])
        self.assertEqual((s.bits,s.finalized,s.current,s.prev_weight),(15,(4,"4"),(6,"6"),900))

    def test_target_days(self):
        s=Finality((33,"33"),(34,"34"),(32,"32"),7,800,401)
        targets = {i:dict(root=str(i)) for i in (35,36)}
        s.step(36,{DAY:ROSTER,DAY+1:dict(ROSTER,x=600)},targets)
        self.assertEqual(s.current,(36,"36"))
        self.assertEqual(s.bits,15)
        s=Finality(prev_weight=800,curr_weight=400)
        s.step(36,{DAY:ROSTER,DAY+1:dict(ROSTER,x=600)},targets)
        self.assertEqual(s.bits,0)

    def test_first_use_and_activity(self):
        entries = [dict(keyId=str(i),weight=400,active=i==0,first=i==2) for i in range(3)]
        day = dict(ROSTER,x=400,f=400,entries=entries)
        self.assertEqual(totals(day), {"0":400,"1":400,"2":400})
        vote = dict(slot=287,sourceEpoch=34,sourceRoot="34",targetEpoch=35,targetRoot="35",day=DAY,
                    rosterRoot="root",committeeIndices=[0,1,2],counts=[3,1,1],
                    keyIndices=[0,1,2],keyIds=["0","1","2"])
        first = [dict(slot=287,keyId=str(i),index=i,w=400,weight=400) for i in range(3)]
        row = dict(epoch=36,height=287,slot=288,day=DAY+1,votes=[vote],first=first,
                   counts=[dict(target="Previous",weight=400,keyId="0")])
        state = Finality((34,"34"),(35,"35"))
        seen,counters = defaultdict(set),Counter()
        include(row,state,{DAY:day},{35:dict(root="35")},seen,counters)
        self.assertEqual((state.prev_weight,state.curr_weight),(400,0))
        self.assertEqual((counters["firstWithoutCredit"],counters["crossDay"]), (2,1))
        include(dict(row,first=[],counts=[]),state,{DAY:day},{35:dict(root="35")},seen,counters)
        self.assertEqual((state.prev_weight,counters["repeated"]),(400,3))
        seen.clear()
        state=Finality((34,"34"),(35,"35"))
        missed = dict(row,votes=[dict(vote,sourceRoot="other")],first=[dict(e,w=0) for e in first],counts=[])
        include(missed,state,{DAY:day},{35:dict(root="35")},seen,counters)
        include(dict(row,first=[],counts=[]),state,{DAY:day},{35:dict(root="35")},seen,counters)
        self.assertEqual(state.prev_weight,0)
        with self.assertRaises(ValueError):
            include(row,state,{DAY:day},{35:dict(root="35")},seen,counters)
        with self.assertRaises(ValueError):
            totals(dict(day,entries=[*entries,entries[0]]))

    def test_roster_change(self):
        roster = dict(ROSTER,entries=[dict(keyId=k,weight=600,active=True,first=False) for k in ("a","b")])
        change=transition(DAY+1,roster,{"a":900,"c":300},dict(height=245,slot=264,root="r"),dict(height=261,slot=280))
        self.assertEqual((change["removed"],change["introduced"],change["reweighted"]),(["c"],["b"],1))
        self.assertEqual(change["effectiveSlot"],288)
        self.assertEqual(change["oldHeight"],245)

    def test_operator_handover(self):
        report = dict(handover=10, takeover=dict(first=11,primary="A",alternate="B",
                      accepted="second",dataHash="work",redeliveryRejected=True))
        bills = [dict(action="relay",first=1,account="A"),dict(action="relay",first=11,account="B",
                                                              tx="second",dataHash="work")]
        check_takeover(report,bills)
        for k,v in (("alternate","A"),("dataHash","changed"),("accepted","first"),("redeliveryRejected",False)):
            altered=deepcopy(report)
            altered["takeover"][k]=v
            with self.assertRaises(ValueError):
                check_takeover(altered,bills)
