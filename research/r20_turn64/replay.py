"""Fresh full-list vs reused-pair replay. No external signer or endpoint."""

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check, u
from research.r20.day_one import report, totals
from research.r20.model import START, ZERO
from research.r20_compact.replay import evidence
from research.r20_medium.build import NAME, reserve
from research.r20_medium.replay import Session
from research.r20_native.replay import start_pin
from research.r20_reuse.tables import columns
from tools.r19.daily_cost import chain, hx
from tools.r19.shs_cost import STATE, Lab, raw

from .source import CLOCK, FIRST, FIXES, eligibility, pins


class Replay(Session):
    def __init__(self, lab, loaded):
        self.lab = lab
        self.clock = CLOCK
        self.pin = loaded.pin
        self.rows, self.frames, self.paths = loaded.rows, loaded.frames, loaded.paths
        self.final = loaded.final
        self.old = 0
        self.confirmed = []
        initial = loaded.initial
        check(
            start_pin(initial) == self.pin == bytes.fromhex(pins()["bootstrap"]),
            "different bootstrap",
        )
        helpers = ["R20Body", "R20Proofs", "PairPermit"]
        for helper in helpers:
            lab.push(helper, "constructor")
        lab.push(
            NAME, "constructor", self.pin, initial, *(lab.addresses[k] for k in helpers)
        )
        self.base = totals(lab.receipts)
        check(
            self.read("bootstrap") == self.pin
            and decode([STATE], self.read("latest"))[0][-1] == 25
            and self.read("authorized", FIRST) == initial[-1][11]
            and self.read("authorized", FIRST + 1) == ZERO,
            "launch",
        )
        self.eligibility = []

    def advance(self, slot, seat):
        day = FIRST + slot // 288
        if slot % 288 == 264:
            check(self.read("authorized", day + 1) == ZERO, "premature authority")
        link = self.link(slot, warm=True)
        check(not link[3], "repeated list")
        expected = eligibility(link, self.rows)
        row = self.submit(slot, link, seat)
        check(
            self.final[slot // 8] == (slot + 16, row["root"])
            and row["tally"][0] == expected["stake"],
            "different signed credit or realization",
        )
        self.eligibility.append(dict(slot=slot, **expected))
        return link

    def crossing(self, slot, after, reuse):
        day = FIRST + slot // 288 + 1
        meta, weights = columns(self.rows[day])
        check(meta[2] == 64, "different approved count")
        plan, roster = (
            self.paths[slot][hx(bytes.fromhex(k) + u(day, 4))] for k in ("0c29", "0c17")
        )
        args = (plan, roster, weights)

        def failed(reason, method, *values):
            self.refuse(reason, method, *values, day=day)

        failed("MissingAuthority()", "reuse", *args)
        failed("BadRoster()", "install", day, self.rows[day])
        self.advance(slot, 1)
        check(self.read("table", day) == ZERO * 6, "unrequested automatic installation")
        if reuse:
            altered = weights[:-1] + bytes([weights[-1] ^ 1])
            for invalid in (columns(self.rows[day - 1])[1], altered, weights[:-9]):
                failed("InvalidWeights()", "reuse", plan, roster, invalid)
            failed("InvalidProof()", "reuse", plan, roster[:-1], weights)
            self.send("reuse", *args, seat=2)
            # Flatten the second reference to the original, validated key pages.
            self.opened(day, 20765)
            failed("AlreadyInstalled()", "reuse", *args)
        else:
            entries = self.rows[day]
            invalid = (*entries[:-1], (bytes(32), *entries[-1][1:]))
            failed("WrongRoster()", "install", day, invalid)
            failed("WrongRoster()", "install", day, entries[:-1])
            self.install(day, 2)
            failed("BadRoster()", "install", day, entries)
        check(self.read("authorized", day + 1) == ZERO, "early activation")
        link = self.advance(after, 2)
        accepted = self.lab.receipts[-1]
        failed("BadSequence()", "advance", evidence(link))
        check(
            accepted["preview"] == 1
            and accepted["calldata"] == self.lab.receipts[-1]["calldata"],
            "different losing submission",
        )
        failed("MissingAuthority()", "reuse", *args)
        self.opened(day, 20765 if reuse else 0)


def run(loaded, out, reuse, offset):
    reserve(out)
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, out)
        s = Replay(lab, loaded)
        print("local deployment", s.base, flush=True)
        for i, day in enumerate(range(FIRST, 20766)):
            s.install(day, 1 + i % 2)
            if day < 20765:
                s.advance(i * 288 + 264, 2 - i % 2)
        prior = totals(lab.receipts[4:])
        print("prefix", prior, flush=True)
        legs = []
        for slot in FIXES:
            start = len(lab.receipts)
            s.crossing(slot, slot + 24 + offset, reuse)
            charges = [r for r in lab.receipts[start:] if r["accepted"]]
            check(len(charges) == 3, "unexpected handover")
            legs.append(
                {
                    "from": slot,
                    "to": slot + 24 + offset,
                    "update": totals(charges[1:]),
                    "inclusive": totals(charges),
                }
            )
            print("leg", legs[-1], flush=True)
        for entry in s.confirmed:
            check(
                hx(s.read("observation", raw(entry["root"]))) == entry["observed"],
                "lost state",
            )
        for day in range(FIRST, 20768):
            s.opened(day, 20765 if reuse and day >= 20766 else 0)
        for r in lab.receipts:
            tx = rpc("eth_getTransactionByHash", r["tx"])
            check(
                tx["value"] == "0x0"
                and hx(keccak(raw(tx["input"]))) == r["calldata"]
                and r["gas"] <= 16_000_000
                and r["size"] <= 125000,
                "receipt boundary",
            )
        return dict(
            report(lab),
            deploy=s.base,
            prefix=prior,
            legs=legs,
            history=s.confirmed,
            eligibility=s.eligibility,
        )


def compare(full, reused):
    for key in ("history", "eligibility", "prefix", "deploy", "runtime"):
        check(full[key] == reused[key], "unequal " + key)

    def updates(report):
        return [
            (r["calldata"], r["seat"], r["preview"])
            for r in report["receipts"]
            if r["action"] == NAME + ".advance" and r["accepted"]
        ]

    check(
        len(updates(full)) == 23 and updates(full) == updates(reused),
        "different sequence",
    )
    check(len(full["eligibility"]) == 23, "different support windows")
    return [
        {
            "slot": a["from"],
            "savedGas": a["update"]["gas"] - b["update"]["gas"],
            "savedBytes": a["update"]["bytes"] - b["update"]["bytes"],
        }
        for a, b in zip(full["legs"], reused["legs"], strict=True)
    ]
