"""Reproduce the two small native histories with the 1,024-seat V39 runtime."""

import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from eth_abi import decode, encode
from eth_hash.auto import keccak

from identity.verify import member
from reader.codec import check, num, u
from research.r20.day_one import report, totals
from research.r20.model import OBS, START, ZERO
from research.r20_catchup.progress import FIRST, Book
from research.r20_catchup.run import accepted
from research.r20_compact.source import make_link, point
from research.r20_large import transport
from research.r20_large.build import NAME, artifact
from research.r20_large_roster import payload as roster
from research.r20_medium.__main__ import BLOCKS, CLOSED
from research.r20_native import turn
from research.r20_reuse import outbound
from research.r20_reuse.membership import inspect_change
from research.r20_routine import budget
from research.r20_turn64.__main__ import save
from tools.r19 import native_relay as wire
from tools.r19 import shs_cost as harness
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import hx, raw

from .build import STARTS, verify

EXPECTED = {
    "action-c": {5776: (118040, 138648), 5800: (115040, 138648)},
    "turn-d": {
        5736: (116880, 138456),
        5768: (93432, 118040),
        6024: (94432, 118040),
        6056: (94560, 118200),
    },
}


def load(directory, name):
    if name == "action-c":
        result, _ = outbound.load(directory)
    else:
        check(name == "turn-d", "unexpected profile")
        result = turn.load(directory, turn.PROFILE, CLOSED, BLOCKS, turn.PIN)
        inspect_change(result[3])
    clock, pin, initial, rows, frames, paths = result
    final = {r["epoch"]: (r["at"], r["root"]) for r in frames.finalizations}
    check(
        pin == STARTS[name]
        and clock.first_day == FIRST
        and clock.slots == 288
        and clock.changes[-1] == (20, 5472)
        and len(final) == len(frames.finalizations)
        and (len(frames), len(final))
        == ((5840, 727) if name == "action-c" else (6096, 759)),
        "unexpected archive",
    )
    return SimpleNamespace(
        clock=clock,
        pin=pin,
        initial=initial,
        rows=rows,
        frames=frames,
        paths=paths,
        final=final,
    )


def delivery(work, rows):
    class Lab(transport.delivery(work, rows)):
        def setup(self, entries, day=FIRST):
            # A single short page is sufficient for each distinct ordered set.
            original = self.call(NAME, "latest")
            pairs, order = roster.pairs(entries), roster.order(entries)
            digest = roster.identity(entries)
            check(
                5 <= len(entries) <= 6 and self.call(NAME, "directory", digest) == ZERO,
                "wrong or duplicate roster",
            )
            self.push(NAME, "register", pairs, order, seat=1, refused="MissingPage()")
            self.push(
                NAME,
                "install",
                day,
                digest,
                roster.weights(entries),
                seat=2,
                refused="MissingPage()",
            )
            (part,) = roster.pages(entries)
            page, _ = self.push(NAME, "stage", part, seat=1, preview=2)
            check(
                raw(self.rpc("eth_getCode", hx(page[-20:]), "latest"))
                == roster.page_data(entries),
                "page bytes",
            )
            self.push(NAME, "stage", part, seat=2, refused="AlreadyInstalled()")
            self.push(
                NAME,
                "register",
                pairs,
                order[:-2] + order[:2],
                seat=2,
                refused="WrongRoster()",
            )
            reply, _ = self.push(NAME, "register", pairs, order, seat=2, preview=1)
            self.directory = raw(self.rpc("eth_getCode", hx(reply[-20:]), "latest"))
            check(
                self.directory == bytes(1) + u(len(entries), 2) + page[-20:] + order,
                "directory bytes",
            )
            self.push(
                NAME, "register", pairs, order, seat=1, refused="AlreadyInstalled()"
            )
            check(
                self.call(NAME, "latest") == original
                and self.call(NAME, "table", day) == bytes(192),
                "registration published a state",
            )

    return Lab


def support(loaded, slot):
    """Read the authenticated participation and counted weight at T+7."""
    through = slot + 23
    fields, state = point(loaded.frames[through - 1])
    state_ce = encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), state])
    words = [state_ce[i : i + 32] for i in range(0, len(state_ce), 32)]

    def opening(key):
        return member(hx(loaded.paths[through][hx(key)]), fields, words, key)

    epoch = through // 8
    population = loaded.rows[FIRST + slot // 288]
    mask = opening(bytes.fromhex("0c19") + u(epoch))
    final = opening(bytes.fromhex("0c1a"))
    check(
        mask[:4] == u(1, 4)
        and len(mask) == 5
        and mask[4] >> len(population) == 0
        and state[2] == through
        and state[4] == epoch
        and len(final) == 145
        and num(final[-8:]) <= epoch,
        "participation not canonical",
    )
    # These complete epochs have one missing last-slot vote before the boundary.
    occupied = [x for i, x in enumerate(population) if mask[4] >> i & 1]
    credit = sum(x[-1] for x in occupied if x[1] and not x[2])
    check(
        len(occupied) == len(population) - 1 and num(final[-16:-8]) == credit,
        "different current credit",
    )
    return credit


class Small(Book):
    def account_order(self, day):
        entries = self.rows[day]
        page = self.read("directory", roster.identity(entries))
        image = raw(self.lab.rpc("eth_getCode", hx(page[-20:]), "latest"))
        ordered = sorted(range(len(entries)), key=lambda i: (entries[i][0], i))
        check(
            image == self.lab.directory
            and image.endswith(b"".join(u(i, 2) for i in ordered))
            and self.read("weightsHash", day) == keccak(roster.weights(entries)),
            "wrong accounts or weights",
        )

    def build_link(self, slot):
        data = make_link(
            self.loaded.clock,
            self.rows,
            self.frames,
            self.paths,
            self.old,
            slot,
            installed=True,
        )
        return data, 7, support(self.loaded, slot)

    def transition(self, slot, seat, reuse):
        day = FIRST + 1 + slot // 288
        previous = self.rows[day - 1]
        current = self.rows[day]
        if roster.pairs(previous) != roster.pairs(current):
            check(
                slot == 5736 and self.pin == turn.PIN and len(current) == 5,
                "unexpected member change",
            )
            self.refuse("NeedNewList()", "reuse", *self.future(slot))
            self.lab.setup(current, day)
            self.install(day, seat)
            method = "replace"
        elif slot >= 5736 and reuse:
            plan, members, weights = self.future(slot)
            self.refuse(
                "InvalidWeights()", "reuse", plan, members, roster.weights(previous)
            )
            self.send("reuse", plan, members, weights, seat=seat)
            self.opened(day, day - 1)
            method = "reuse"
        else:
            self.install(day, seat)
            method = "install"
        self.assert_public()
        check(
            self.head("frontier") == self.cursor
            and self.read("authorized", day + 1) == ZERO,
            "premature advancement",
        )
        return method


def exercise(lab, loaded, work, name, stops, reuse):
    b = Small(lab, loaded, stops, 39)
    b.install(FIRST, 1)
    rows = lab.receipts
    setup = accepted(rows)
    snapshots = []
    transitions = []

    def post(slot, seat, how):
        initial = len(rows)
        b.finish(slot, seat, how)
        result = b.confirmed[-1]
        wanted = EXPECTED[name].get(slot)
        if wanted is not None:
            check(tuple(result["tally"][:2]) == wanted, "different counted weight")
        if how != "handover":
            data = encode([OBS], [b.mark(b.public)])
            check(
                len(data) == 480
                and hx(keccak(data)) == b.publications[-1]["commitment"],
                "publication preimage",
            )
            with (work / f"{slot}.abi").open("xb") as stream:
                stream.write(data)
            snapshots.append((slot, accepted(rows[initial:])))
        return accepted(rows[initial:])

    def transfer(slot, seat):
        day = FIRST + 1 + slot // 288
        check(b.read("authorized", day) == ZERO, "premature authority")
        if slot >= 5736:
            b.refuse("MissingAuthority()", "reuse", *b.future(slot))
        usage = post(slot, seat, "handover")
        boundary = len(rows)
        mode = b.transition(slot, 3 - seat, reuse)
        transitions.append(
            {
                "day": day,
                "slot": slot,
                "handover": usage,
                "mode": mode,
                "table": accepted(rows[boundary:]),
                "count": len(b.rows[day]),
            }
        )

    for i in range(20):
        transfer(264 + i * 288, 1 + i % 2)
    if name == "action-c":
        post(5776, 2, "catchUp")
        post(5800, 1, "advance")
        # Identical bytes after success, submitted by the other operator.
        active = rows[-1]
        packet = (work / active["dataFile"]).read_bytes()
        (message,) = decode(["bytes"], packet[4:])
        b.refuse("BadSequence()", "advance", message, seat=2)
    else:
        post(5768, 2, "catchUp")
        transfer(6024, 1)
        post(6056, 1, "catchUp")
    check(
        len(b.publications) == 2
        and rows[-1]["calldata"] == rows[-2]["calldata"]
        and not rows[-1]["accepted"]
        and rows[-2]["accepted"]
        and rows[-1]["seat"] != rows[-2]["seat"],
        "terminal duplicate",
    )
    result = report(lab)
    for row in rows:
        del row["simulationMs"], row["inclusionMs"]
    result.update(
        version=39,
        bootstrap=hx(loaded.pin),
        profile=name,
        stops=stops,
        reuse=reuse,
        transitions=transitions,
        publications=b.publications,
        frontiers=b.confirmed,
        posts=snapshots,
        setup=setup,
        accepted=accepted(rows),
        rejected=totals([r for r in rows if not r["accepted"]]),
    )
    return result


def main(directory, build, work, name, split, full):
    spec = verify(build, name)
    budget.fresh(work, [directory, build])
    loaded = load(directory, name)
    print(name, "sealed", len(loaded.frames), len(loaded.final), flush=True)
    stops = (4, 8) if split else (8,)
    with (
        patch.object(harness, "artifact", artifact),
        chain(timestamp=START // 1000) as rpc,
    ):
        lab = delivery(work, loaded.rows)(rpc, build / "lab/work/foundry-out")
        result = exercise(lab, loaded, work, name, stops, not full)
    check(
        all(
            result["runtime"][k] == "0x" + v["runtime"]
            for k, v in spec["sizes"].items()
        ),
        "runtime mismatch",
    )
    budget.space(work)
    print(save(work / "run.json", result), result["accepted"], result["publications"])


if __name__ == "__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("directory", type=Path)
    cmd.add_argument("build", type=Path)
    cmd.add_argument("work", type=Path)
    cmd.add_argument("name", choices=STARTS)
    cmd.add_argument("--split", action="store_true")
    cmd.add_argument("--full", action="store_true")
    args = cmd.parse_args()
    main(
        args.directory.resolve(),
        args.build.resolve(),
        args.work.resolve(),
        args.name,
        args.split,
        args.full,
    )
