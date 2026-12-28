"""Relay daily authorization privately in the lab, publishing only selected roots."""

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, num, u
from research.r20.model import OBS, ZERO, commitment
from research.r20_compact.replay import REMEMBERED, SUPPORT, evidence
from research.r20_compact.source import history
from research.r20_large import transport
from research.r20_large_input import source
from research.r20_medium.replay import Session
from research.r20_native.replay import describe, start_pin
from research.r20_reuse.tables import columns
from tools.r19.shs_cost import STATE, hx, raw

from .build import NAME, VERSIONS

FIRST = 20746
STAGE = hx(keccak(b"Handover(uint32,bytes32,bytes32)"))
PUBLISH = hx(keccak(b"Advanced(bytes32,uint64,bytes32,uint64)"))


def scope(
    controller, pin, cursor, published, through, day, roster, weights, link, version
):
    check(version in VERSIONS, "unknown continuation domain")
    return keccak(
        encode(
            [
                "address",
                "bytes32",
                "uint32",
                "bytes32",
                *(["bytes32"] if version < 32 else []),
                "uint64",
                "uint32",
                "bytes32",
                "bytes32",
                "bytes32",
            ],
            [
                controller,
                pin,
                version,
                cursor[1],
                *([published[1]] if version < 32 else []),
                through,
                day,
                roster,
                keccak(weights),
                keccak(evidence(link)),
            ],
        )
    )


def marker(s, span=23):
    return (s, s[4] + 16, s[4] + span, s[9])


class Book(Session):
    """Track the public archive and the separate consensus handover frontier."""

    def __init__(self, lab, loaded, stops, version=30):
        check(version in VERSIONS, "unexpected controller version")
        self.version = version
        self.loaded = loaded
        self.spans = {}
        self.lab = lab
        self.clock = source.CLOCK
        self.pin = loaded.pin
        self.rows, self.frames, self.paths = loaded.rows, loaded.frames, loaded.paths
        self.final = loaded.final
        self.stops = stops
        self.old = 0
        self.confirmed = []
        self.publications = []
        check(start_pin(loaded.initial) == self.pin, "wrong native pin")
        helpers = ("R20Body", "R20Proofs", "PairPermit")
        for key in helpers:
            lab.push(key, "constructor")
        lab.push(
            NAME,
            "constructor",
            self.pin,
            loaded.initial,
            *(lab.addresses[x] for x in helpers),
        )
        self.address = lab.addresses[NAME]
        self.public = self.head("latest")
        self.cursor = self.public
        check(
            self.read("bootstrap") == self.pin
            and self.public[1] == loaded.initial[2]
            and self.public[5] == 0
            and self.public[-1] == self.version
            and self.public == self.head("frontier")
            and self.read("authorized", FIRST) == loaded.initial[-1][11]
            and self.read("authorized", FIRST + 1) == ZERO
            and self.read("lastHeight") == ZERO,
            "wrong initial state",
        )
        self.assert_public()
        self.setup = len(lab.receipts)

    account_order = transport.account_order
    install = transport.install

    def head(self, method):
        return decode([STATE], self.read(method))[0]

    def mark(self, state):
        return marker(state, self.spans[state[4]])

    def assert_public(self):
        check(
            self.head("latest") == self.public
            and num(self.read("lastHeight")) == self.public[5],
            "unexpected publication",
        )
        expected = commitment(self.mark(self.public)) if self.public[5] else ZERO
        check(
            self.read("observation", self.public[1]) == expected, "unexpected archive"
        )

    def refuse(self, reason, method, *args, seat=1):
        def storage():
            return self.lab.rpc("eth_getProof", self.address, [], "latest")[
                "storageHash"
            ]

        old = storage()
        self.lab.push(NAME, method, *args, seat=seat, refused=reason)
        check(storage() == old, "storage changed on refusal")
        self.assert_public()

    def future(self, slot):
        day = FIRST + 1 + slot // 288
        _, rows = columns(self.rows[day])
        plan, roster = (
            self.paths[slot][hx(bytes.fromhex(k) + u(day, 4))] for k in ("0c29", "0c17")
        )
        return plan, roster, rows

    def open_next(self, slot, reuse, seat):
        day = FIRST + 1 + slot // 288
        if slot >= 5736 and reuse:
            plan, roster, rows = self.future(slot)
            self.refuse("InvalidWeights()", "reuse", plan, roster, rows[:-9])
            self.send("reuse", plan, roster, rows, seat=seat)
            self.opened(day, 20765)
        else:
            self.install(day, seat)
        self.assert_public()
        check(
            self.head("frontier") == self.cursor
            and self.read("authorized", day + 1) == ZERO,
            "installed too early",
        )

    def publish_event(self, s, logs):
        expected = self.mark(s)
        key = commitment(expected)
        (record,) = [l for l in logs if l["topics"][0] == REMEMBERED]
        (event,) = [l for l in logs if l["topics"][0] == PUBLISH]
        check(
            record["topics"][1:] == [hx(s[1]), hx(key)]
            and raw(record["data"]) == encode([OBS], [expected])
            and event["topics"][1:] == [hx(s[1]), hx(u(s[5], 32))]
            and raw(event["data"]) == encode(["bytes32", "uint64"], [s[2], s[6]])
            and self.read("observation", s[1]) == key,
            "unexpected publication event",
        )
        self.publications.append(
            {
                "from": self.public[5],
                "to": s[5],
                "root": hx(s[1]),
                "commitment": hx(key),
            }
        )
        self.public = s
        self.assert_public()

    def prepare(self, slot, day, link, seat):
        roster = self.read("authorized", day)
        weights = transport.roster.weights(self.rows[day])
        through = num(self.read("supportedSlot"))
        check(
            self.head("frontier") == self.cursor
            and through == (self.old + self.spans[self.old] if self.old else 0),
            "wrong frontier",
        )
        future = self.read("authorized", day + 1)
        selected = describe(self.frames[slot - 1])[1]
        check(
            self.read("observation", selected) == ZERO,
            "unexpected previous observation",
        )
        context = scope(
            self.address,
            self.pin,
            self.cursor,
            self.public,
            through,
            day,
            roster,
            weights,
            link,
            self.version,
        )
        start, state = 0, b""
        stops = (*self.stops[:-1], len(link[-1]))
        check(tuple(sorted(set(stops))) == stops, "stopping point past selected end")
        for i, stop in enumerate(stops):
            packet = self.projection(link, start)
            data = transport.envelope(packet, weights, state, start, stop)
            actor = seat if (len(self.stops) - i) % 2 else 3 - seat
            if stop == len(link[-1]):
                return data
            answer, events = self.send("prepare", data, seat=actor)
            self.assert_public()
            check(
                not answer
                and len(events) == 1
                and self.cursor == self.head("frontier")
                and num(self.read("supportedSlot")) == through
                and self.read("authorized", day + 1) == future
                and self.read("observation", selected) == ZERO
                and self.read("frontierReceipt", selected) == ZERO,
                "partial work changed public state",
            )
            record = events[0]
            state = decode(["bytes"], raw(record["data"]))[0]
            if self.version >= 34:
                from research.r20_frames.wire import tag

                key = tag(context, stop, state, link)
            else:
                key = keccak(
                    encode(
                        ["bytes32", "uint8", "bytes32"], [context, stop, keccak(state)]
                    )
                )
            check(
                record["address"] == self.address
                and record["topics"]
                == [transport.PREPARED, hx(context), hx(u(stop, 32)), hx(key)]
                and self.recorded(context, stop, key),
                "unexpected preparation",
            )
            self.last_tag = key
            self.prepared_piece = (context, stop, data)
            start = stop
        raise ValueError("no completion frame")

    def recorded(self, context, stop, key):
        if self.version < 32:
            return num(self.read("prepared", key)) == 1
        return key != ZERO and self.read("progress", context, stop) == key

    def projection(self, link, start):
        if self.version >= 34:
            from research.r20_frames.wire import remaining

            return remaining(link, start)
        return link

    def resume_after_fix(self, data, link, day, seat):
        # A newly published handover changed the app's ancestry requirement.
        # The original vote computation still names the same verified frontier.
        from research.r20_large_meter.evidence import ENVELOPE, read

        (sealed,), weights, memo, start, stop = read(ENVELOPE, data)
        context, position, prepared = self.prepared_piece
        check(
            start == position
            and stop == len(link[-1])
            and memo
            and evidence(sealed) == evidence(self.projection(link, start)),
            "unexpected resume",
        )
        expected = scope(
            self.address,
            self.pin,
            self.cursor,
            self.public,
            num(self.read("supportedSlot")),
            day,
            self.read("authorized", day),
            weights,
            link,
            self.version,
        )
        check(
            expected == context and self.recorded(expected, start, self.last_tag),
            "wrong continuation",
        )
        self.refuse("AlreadyInstalled()", "prepare", prepared, seat=seat)

        def wrong(candidate, rows, prior, reason):
            msg = transport.envelope(candidate, rows, prior, start, stop)
            self.refuse(reason, "advance", msg, seat=3 - seat)

        wrong(sealed, weights, memo[:-1], "BadSequence()")
        wrong(sealed, weights[:-1] + bytes([weights[-1] ^ 1]), memo, "WrongRoster()")
        wrong(
            (*sealed[:2], sealed[2][:-1], *sealed[3:]), weights, memo, "BadSequence()"
        )
        if self.version >= 34:
            from research.r20_frames.controls import recheck

            recheck(wrong, sealed, link, weights, memo)
        check(self.recorded(context, start, self.last_tag), "lost preparation")
        return data

    def contest(self, slot, day, link, data, seat):
        """A separate relay publishes the last fix while the next step is in flight."""
        check(
            len(self.stops) > 1 and self.old == 6024 and self.public[5] == 264,
            "trial window",
        )
        tag = self.last_tag
        stale = history(self.frames, self.public[5], slot)
        prior = history(self.frames, self.public[5], self.old)
        fields = self.frames[self.old - 1][1]
        self.refuse("WrongState()", "publishFix", self.frames[self.old - 2][1], prior)
        self.refuse("BadWitness()", "publishFix", fields, prior[:-1])
        self.release_fix(seat if self.version < 32 else 0)
        check(
            self.recorded(*self.prepared_piece[:2], tag)
            and self.head("frontier") == self.public,
            "stale tag lost",
        )
        self.refuse("BadSequence()", "catchUp", data, stale, seat=3 - seat)
        if self.version >= 32:
            return self.resume_after_fix(data, link, day, seat)
        self.refuse("BadSequence()", "advance", data, seat=3 - seat)
        new = self.prepare(slot, day, link, 3 - seat)
        check(
            new == data
            and tag != self.last_tag
            and num(self.read("prepared", tag)) == 1,
            "wrong renewed progress",
        )
        return new

    def build_link(self, slot):
        from research.r20_early_input.prefix import early_link

        return early_link(self.loaded, self.old, slot, min(slot + 23, len(self.frames)))

    def finish(self, slot, seat, mode):
        day = FIRST + slot // 288
        if self.version >= 33:
            from research.r20.local import advance_time
            from research.r20.model import START

            link, offset, credit = self.build_link(slot)
            check(1 <= offset <= 7 and len(link[-1]) == offset + 1, "support window")
            advance_time(
                self.lab.rpc,
                (START + (slot + 16 + offset) * self.clock.slot_ms) // 1000 + 60,
            )
        else:
            link = self.link(slot, warm=True)
            credit = source.eligibility(link, self.rows)["stake"]
        check(not link[3], "unexpected full list")
        span = 15 + len(link[-1])
        self.spans[slot] = span
        data = self.prepare(slot, day, link, seat)
        old = self.old
        if mode == "race":
            data = self.contest(slot, day, link, data, seat)
        published = self.public[5]
        extra = b""
        if mode == "handover":
            answer, logs = self.send("handover", data, seat=seat)
            check(not answer, "unexpected handover response")
        elif mode in ("advance", "race"):
            check(old == published, "needs both history paths")
            answer, logs = self.send("advance", data, seat=seat)
        elif mode == "catchUp":
            check(old > published, "missing handovers")
            extra = history(self.frames, published, slot)
            self.refuse("BadSequence()", "advance", data)
            self.refuse("BadSequence()", "handover", data)
            self.refuse("WrongAncestor()", "catchUp", data, b"\x01\x00")
            self.refuse("BadWitness()", "catchUp", data, extra[:-1])
            answer, logs = self.send("catchUp", data, extra, seat=seat)
        else:
            raise ValueError("unknown disposition")
        state = self.frames[slot - 1][1]
        at, e, sr, _ = describe(self.frames[slot - 1])
        target = describe(self.frames[slot + 15])[1]
        end = describe(self.frames[slot + span - 1])[1]
        s = (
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
            target,
            self.version,
        )
        check(
            self.head("frontier") == s
            and self.read("frontierReceipt", e) == commitment(self.mark(s))
            and self.read("observation", target)
            == self.read("observation", end)
            == ZERO
            and self.final[slot // 8] == (slot + 16, hx(e))
            and at == slot,
            "wrong verified state",
        )
        (support,) = [r for r in logs if r["topics"][0] == SUPPORT]
        through, votes, w, x, f = decode(["uint64"] * 5, raw(support["data"]))
        check(
            support["topics"][1:] == [hx(u(slot // 8 + 2, 32)), hx(target), hx(end)]
            and through == num(self.read("supportedSlot")) == slot + span
            and votes == credit
            and columns(self.rows[day])[0][3:] == (w, x, f)
            and 6 * votes > 2 * max(2 * x, w - f),
            "incorrect native tally",
        )
        if state[12] != ZERO:
            check(
                through // 288 == slot // 288
                and slot % 288 == 264
                and self.read("authorized", day + 1) == state[12],
                "incorrect next authority",
            )
        if mode == "handover":
            (staged,) = [r for r in logs if r["topics"][0] == STAGE]
            check(
                staged["topics"][1:] == [hx(u(day + 1, 32)), hx(e), hx(state[12])]
                and not any(r["topics"][0] in (REMEMBERED, PUBLISH) for r in logs)
                and self.read("observation", e) == ZERO,
                "published a handover",
            )
            self.assert_public()
        else:
            check(decode([STATE], answer) == (s,), "incorrect result")
            self.publish_event(s, logs)
        self.cursor = s
        self.old = slot
        self.confirmed.append(
            {
                "mode": mode,
                "from": old,
                "slot": slot,
                "root": hx(e),
                "target": hx(target),
                "support": hx(end),
                "tally": [votes, w, x, f],
                "published": self.public[5],
                "pathBytes": len(link[2]),
                "extraBytes": len(extra),
                "proof": hx(keccak(extra)) if extra else None,
            }
        )
        if mode == "catchUp":
            self.refuse("BadSequence()", "catchUp", data, extra, seat=3 - seat)
        if mode == "race":
            self.refuse("BadSequence()", "advance", data, seat=3 - seat)

    def release_fix(self, seat):
        slot = self.old
        extra = history(self.frames, self.public[5], slot)
        fields = self.frames[slot - 1][1]
        if seat == 0:
            answer, logs = self.lab.push(
                NAME, "publishFix", fields, extra, seat=0, preview=2
            )
        else:
            answer, logs = self.send("publishFix", fields, extra, seat=seat)
        check(decode([STATE], answer) == (self.cursor,), "unexpected stored point")
        self.publish_event(self.cursor, logs)
        self.refuse(
            "BadSequence()", "publishFix", fields, extra, seat=3 - seat if seat else 1
        )
