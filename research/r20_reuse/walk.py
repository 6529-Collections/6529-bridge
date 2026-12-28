"""Follow disjoint compact windows on a preselected, independently pinned branch."""

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.model import ZERO, commitment
from research.r20_compact import replay
from research.r20_compact.source import make_link
from research.r20_native.replay import describe
from tools.r19.daily_cost import hx

from .replay import NAME, observed
from .tables import encoded_ids


class Walk:
    """Receive support for E. Neither T nor its last supporter becomes an anchor."""

    def __init__(self, lab, loaded):
        self.lab = lab
        self.clock, pin, self.start, self.lists, self.frames, self.paths = loaded
        check(
            replay.start_pin(self.start) == pin == lab.call(NAME, "bootstrap"),
            "bootstrap",
        )
        check(
            lab.call(NAME, "authorized", self.clock.first_day) == self.start[-1][11],
            "initial roster",
        )
        self.by_slot = {
            f[1][4] * 8: h
            for h, f in enumerate(self.frames, 1)
            if describe(f)[0] == f[1][4] * 8
        }
        self.saved = []
        self.published = []
        self.old = 0

    def build(self, slot):
        check(slot in self.by_slot, "no real checkpoint block at the requested slot")
        h = self.by_slot[slot]
        day = self.clock.first_day + slot // self.clock.slots
        state = self.frames[h - 1][1]
        root = state[11]
        check(
            day in self.lists
            and self.lab.call(NAME, "authorized", day) == root != ZERO,
            "no prior authorization",
        )
        table = self.lab.call(NAME, "table", day)
        warm = table[:32] != ZERO
        if warm:
            check(
                self.lab.call(NAME, "identities", day)
                == encoded_ids(root, self.lists[day]),
                "installed identities",
            )
        return make_link(
            self.clock, self.lists, self.frames, self.paths, self.old, h, installed=warm
        )

    def verify(self, link, o, support):
        s = o[0]
        h = s[5]
        f = self.frames[h - 1]
        slot, root, state, _ = describe(f)
        day = self.clock.first_day + slot // self.clock.slots
        rule = next(
            r for r, activation in reversed(self.clock.changes) if slot >= activation
        )
        check(
            s[:9]
            == (
                self.start[-1][0],
                root,
                state,
                slot // 8,
                slot,
                h,
                f[1][3],
                rule,
                self.start[4][rule - 1],
            ),
            "wrong selected fields",
        )
        check(
            s[9] == f[1][11] == o[3]
            and s[10] == describe(self.frames[h + 15])[1]
            and s[11] == 24
            and o[1:3] == (slot + 16, slot + 23)
            and self.lab.call(NAME, "latest") == encode([replay.STATE], [s])
            and self.lab.call(NAME, "supportedSlot") == encode(["uint64"], [slot + 23]),
            "wrong supporter or continuation",
        )
        for prior in self.saved:
            check(
                self.lab.call(NAME, "observation", prior[0][1]) == commitment(prior),
                "lost prior observation",
            )
        check(
            self.lab.call(NAME, "observation", root) == commitment(o)
            and self.lab.call(NAME, "observation", s[10]) == ZERO,
            "wrong realization scope",
        )
        rows = self.lists[day]
        check(
            self.lab.call(NAME, "identities", day) == encoded_ids(s[9], rows),
            "daily identity read",
        )
        check(
            support[1:]
            == (
                sum(x[-1] for x in rows),
                sum(x[-1] for x in rows if x[1]),
                sum(x[-1] for x in rows if x[2]),
            ),
            "wrong roster totals",
        )
        if f[1][12] != ZERO:
            check(
                slot + 23 < (day - self.clock.first_day + 1) * self.clock.slots
                and self.lab.call(NAME, "authorized", day + 1) == f[1][12]
                and f[1][13] == (day - self.clock.first_day + 1) * self.clock.slots,
                "wrong successor",
            )
        self.saved.append(o)
        self.old = h
        self.published.append(
            dict(
                observed(self.lab, o),
                day=day,
                rule=rule,
                height=h,
                tally=support,
                suppliedRows=len(link[3]),
                nextRoot=hx(f[1][12]),
                proofDigest=hx(keccak(replay.evidence(link))),
                tx=self.lab.receipts[-1]["action"],
            )
        )
        return o

    def submit(self, link, seat):
        sample, support = replay.submit(
            self.lab, link, seat=seat, contract=NAME, version=24
        )
        return self.verify(link, sample, support), support

    def advance(self, slot, seat):
        return self.submit(self.build(slot), seat)[0]
