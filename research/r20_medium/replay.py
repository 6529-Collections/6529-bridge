"""All submissions use an ephemeral Prague lab. The signed old body is never altered."""

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, num, u
from research.r20.day_one import report, totals
from research.r20.model import OBS, START, ZERO, commitment
from research.r20_compact.replay import REMEMBERED, SUPPORT, evidence
from research.r20_compact.source import make_link
from research.r20_native.replay import describe, start_pin
from research.r20_reuse.membership import advance_clock
from research.r20_reuse.replay import table
from research.r20_reuse.tables import columns, encoded_ids
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import STATE, Lab

from .build import ACTION, ANCHOR, NAME, TURN, calendar
from .source import HEAD


def at(seq, i, value):
    return (*seq[:i], value, *seq[i + 1 :])


class Session:
    def __init__(self, lab, loaded):
        self.lab = lab
        self.clock, self.pin, start, self.rows, self.frames, self.paths = loaded
        self.old = 0
        self.confirmed = []
        check(
            start_pin(start) == self.pin and calendar(self.pin) == self.clock,
            "wrong profile",
        )
        helpers = ["R20Body", "R20Proofs", "PairPermit"]
        for helper in helpers:
            lab.push(helper, "constructor")
        lab.push(
            NAME, "constructor", self.pin, start, *(lab.addresses[k] for k in helpers)
        )
        self.base = totals(lab.receipts)
        check(
            self.read("bootstrap") == self.pin
            and decode([STATE], self.read("latest"))[0][-1] == 25
            and self.read("authorized", 20746) == start[-1][11]
            and self.read("authorized", 20747) == ZERO,
            "wrong launch",
        )

    def read(self, key, *args):
        return self.lab.call(NAME, key, *args)

    def send(self, method, *args, seat=1):
        return self.lab.push(NAME, method, *args, seat=seat, preview=3 - seat)

    def refuse(self, error, method, *args, day=20747):
        def snapshot():
            return (
                self.read("latest"),
                self.read("supportedSlot"),
                self.read("authorized", day),
                self.read("table", day),
                self.read("observation", describe(self.frames[263])[1]),
            )

        prior = snapshot()
        self.lab.push(NAME, method, *args, refused=error, seat=1)
        check(prior == snapshot(), "changed after " + error)

    def account_order(self, day):
        """Compare both stored words to the original native stable account sort."""
        layout = self.lab.artifacts[NAME]["storageLayout"]
        (rosters,) = [x for x in layout["storage"] if x["label"] == "rosters"]
        day_type = layout["types"][rosters["type"]]["value"]
        (pair,) = [
            x
            for x in layout["types"][day_type]["members"]
            if x["label"] == "accountOrder"
        ]
        index = num(
            keccak(encode(["uint32", "uint256"], [day, int(rosters["slot"])]))
        ) + int(pair["slot"])
        rows = self.rows[day]
        order = bytes(
            sorted(range(len(rows)), key=lambda i: (rows[i][0], rows[i][3]))
        ).ljust(64, b"\0")
        for i in range(2):
            value = self.lab.rpc(
                "eth_getStorageAt", self.lab.addresses[NAME], hex(index + i), "latest"
            )
            check(
                raw(value)[::-1] == order[32 * i : 32 * (i + 1)],
                "different account position",
            )

    def opened(self, day, borrowed=0):
        root = self.read("authorized", day)
        check(
            root != ZERO
            and self.read("table", day) == table(self.rows[day], root, borrowed)
            and self.read("identities", day) == encoded_ids(root, self.rows[day]),
            "wrong table",
        )
        self.account_order(day)

    def install(self, day, seat):
        old = self.read("latest")
        self.send("install", day, self.rows[day], seat=seat)
        self.opened(day)
        check(self.read("latest") == old, "installation changed head")

    def link(self, slot, warm=False):
        advance_clock(self.lab, slot)
        return make_link(
            self.clock,
            self.rows,
            self.frames,
            self.paths,
            self.old,
            slot,
            installed=warm,
        )

    def submit(self, slot, link, seat=2):
        f = self.frames[slot - 1]
        day = self.clock.first_day + slot // self.clock.slots
        frame_slot, e, sr, _ = describe(f)
        t = describe(self.frames[slot + 15])[1]
        last = describe(self.frames[slot + 22])[1]
        state = f[1]
        selected = (
            state[0],
            e,
            sr,
            state[4],
            slot,
            state[2],
            state[3],
            state[1],
            state[16],
            state[11],
            t,
            25,
        )
        observed = (selected, slot + 16, slot + 23, state[11])
        check(
            frame_slot == slot == state[2]
            and self.read("authorized", day) == state[11],
            "wrong old root",
        )
        data = evidence(link)
        reply, logs = self.send("advance", data, seat=seat)
        check(
            decode([STATE], reply) == (selected,)
            and self.read("latest") == reply
            and self.read("observation", e) == commitment(observed)
            and self.read("observation", t) == self.read("observation", last) == ZERO
            and num(self.read("supportedSlot")) == slot + 23
            and decode(["uint32", "bytes32"], self.read("effectiveRule", slot))
            == (state[1], state[16]),
            "wrong selected checkpoint",
        )
        check(
            all(log["address"] == self.lab.addresses[NAME] for log in logs),
            "event origin",
        )
        (remember,) = [x for x in logs if x["topics"][0] == REMEMBERED]
        (supported,) = [x for x in logs if x["topics"][0] == SUPPORT]
        check(
            remember["topics"][1:] == [hx(e), hx(commitment(observed))]
            and raw(remember["data"]) == encode([OBS], [observed])
            and supported["topics"][1:] == [hx(u(slot // 8 + 2, 32)), hx(t), hx(last)],
            "unexpected logs",
        )
        through, credit, w, x, first = decode(["uint64"] * 5, raw(supported["data"]))
        check(
            through == slot + 23
            and 6 * credit > 2 * max(2 * x, w - first)
            and columns(self.rows[day])[0][3:] == (w, x, first),
            "wrong endorsement",
        )
        self.account_order(day)
        if state[12] != ZERO:
            check(
                through % 288 == 287 and self.read("authorized", day + 1) == state[12],
                "wrong handover",
            )
        if self.pin == ANCHOR:
            check(
                (last, credit, w, x, first) == (HEAD, 1784500, 2064000, 2064000, 0)
                and slot == 264
                and state[1] == 1
                and len(link[3]) == 0,
                "wrong Trial 04",
            )
        row = {
            "slot": slot,
            "root": hx(e),
            "t": hx(t),
            "last": hx(last),
            "roster": hx(state[11]),
            "digest": hx(keccak(data)),
            "tally": [credit, w, x, first],
            "observed": hx(commitment(observed)),
        }
        self.confirmed.append(row)
        self.old = slot
        return row

    def medium(self):
        old, new = self.rows[20746], self.rows[20747]
        self.refuse("BadRoster()", "install", 20747, new)
        # Swapping the two central positions must break global native order.
        changed = [*old]
        changed[31], changed[32] = changed[32], changed[31]
        self.refuse("WrongRoster()", "install", 20746, changed, day=20746)
        self.install(20746, 1)
        link = self.link(264, warm=True)
        self.refuse("BadRoster()", "install", 20746, old, day=20746)
        self.refuse("MissingAuthority()", "reuse", b"", b"", b"")

        def reject(proof, reason):
            self.refuse(reason, "advance", evidence(proof))

        reject(at(link, 2, link[2][:-1] + bytes([link[2][-1] ^ 1])), "WrongHistory()")
        reject(
            at(
                link,
                5,
                at(link[5], 3, self.paths[279][hx(bytes.fromhex("0c19") + u(33))]),
            ),
            "WrongKey()",
        )
        reject(at(link, 5, at(link[5], 5, link[5][4])), "WrongKey()")
        reject(at(link, 5, at(link[5], 8, link[5][7])), "WrongBlock()")
        reject((*link[:-1], link[-1][:-1]), "BadSequence()")
        reject((*link[:-1], link[-1][:-2]), "BadLink()")
        reject(
            (*link[:-1], at(link[-1], 7, at(link[-1][7], 4, [b""]))), "InvalidPoint()"
        )
        check(self.read("authorized", 20747) == ZERO, "premature successor")
        self.submit(264, link)
        reject(link, "BadSequence()")
        check(self.read("table", 20747) == ZERO * 6, "new table was inferred")
        self.install(20747, 2)
        self.opened(20746)
        self.refuse("MissingAuthority()", "reuse", b"", b"", b"")

    def change(self, slot, day, reuse):
        check(self.read("authorized", day) == ZERO, "premature change")
        warm = self.read("table", day - 1) != ZERO * 6
        self.submit(slot, self.link(slot, warm))
        _, weights = columns(self.rows[day])
        args = [
            self.paths[slot][hx(bytes.fromhex(k) + u(day, 4))] for k in ("0c29", "0c17")
        ]
        if reuse:
            invalid = columns(self.rows[day - 1])[1]
            self.refuse("InvalidWeights()", "reuse", *args, invalid, day=day)
            self.send("reuse", *args, weights)
            self.opened(day, day - 1)
        else:
            self.refuse("NeedNewList()", "reuse", *args, weights, day=day)
            self.install(day, 1)

    def small(self):
        for i, slot in enumerate(range(264, 5736, 288)):
            self.submit(slot, self.link(slot), seat=1 + i % 2)
        same = self.pin == ACTION
        self.change(5736, 20766, same)
        if same:
            for slot, weight in ((5776, 118040), (5800, 115040)):
                row = self.submit(slot, self.link(slot, warm=True))
                check(row["tally"] == [weight, 138648, 138648, 0], "different action-c")
        else:
            check(self.pin == TURN and len(self.rows[20766]) == 5, "wrong replacement")
            self.submit(5768, self.link(5768, warm=True))
            self.change(6024, 20767, True)
            self.submit(6056, self.link(6056, warm=True))
            self.opened(20766)


def replay(loaded, out):
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, out)
        s = Session(lab, loaded)
        if s.pin == ANCHOR:
            s.medium()
        else:
            s.small()
        for row in s.confirmed:
            check(
                hx(s.read("observation", raw(row["root"]))) == row["observed"],
                "lost checkpoint",
            )
        for row in lab.receipts:
            tx = rpc("eth_getTransactionByHash", row["tx"])
            check(
                tx["value"] == "0x0"
                and hx(keccak(raw(tx["input"]))) == row["calldata"]
                and row["size"] <= 125000
                and row["gas"] <= 16_000_000,
                "transaction scope",
            )
        result = report(lab)
        result.update(pin=hx(s.pin), setup=s.base, history=s.confirmed)
        return result
