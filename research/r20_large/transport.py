"""Offline, zero-value lab transport and per-stage checks for the V29 experiment."""

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, num, u
from research.r20.model import ZERO
from research.r20_compact.replay import evidence
from research.r20_large_input import source
from research.r20_large_roster import payload as roster
from research.r20_native.replay import describe
from research.r20_small64 import run as v27
from tools.r19.compact import LINK
from tools.r19.shs_cost import STATE, hx, raw

from .build import MODULES, NAME

PREPARED = hx(keccak(b"Prepared(bytes32,uint8,bytes32,bytes)"))


def delivery(work, rows):
    class Lab(v27.delivery(work, 29, rows)):
        def push(self, name, method, *args, **kw):
            active = method == "constructor" and name == NAME
            if active:
                for item in MODULES[3:]:
                    self.push(item, "constructor")
            result = super().push(name, method, *args, **kw)
            if active:
                self.setup(rows[20746])
            return result

        def setup(self, entries):
            root = self.call(NAME, "latest")
            pairs = roster.pairs(entries)
            order = roster.order(entries)
            keys = keccak(pairs)
            expected = b""
            for i, part in enumerate(roster.pages(entries)):
                actor = 1 + i % 2
                reply, _ = self.push(NAME, "stage", part, seat=actor, preview=3 - actor)
                expected += reply[-20:]
                code = raw(self.rpc("eth_getCode", hx(reply[-20:]), "latest"))
                check(
                    code == roster.page_data(entries[32 * i : 32 * (i + 1)]),
                    "staged bytes",
                )
                if i == 0:
                    self.push(NAME, "stage", part, seat=2, refused="AlreadyInstalled()")
                    self.push(
                        NAME, "register", pairs, order, seat=2, refused="MissingPage()"
                    )
                    self.push(
                        NAME,
                        "install",
                        20746,
                        keys,
                        roster.weights(entries),
                        seat=1,
                        refused="MissingPage()",
                    )
                    check(
                        self.call(NAME, "latest") == root
                        and self.call(NAME, "directory", keys) == ZERO,
                        "interrupted",
                    )
            self.push(
                NAME,
                "register",
                pairs,
                order[:-2] + order[:2],
                seat=2,
                refused="WrongRoster()",
            )
            reply, _ = self.push(NAME, "register", pairs, order, seat=1, preview=2)
            self.directory = raw(self.rpc("eth_getCode", hx(reply[-20:]), "latest"))
            check(
                self.directory == bytes(1) + u(len(entries), 2) + expected + order,
                "directory",
            )
            self.push(
                NAME, "register", pairs, order, seat=2, refused="AlreadyInstalled()"
            )
            check(
                self.call(NAME, "latest") == root
                and self.call(NAME, "table", 20746) == bytes(192),
                "premature publication",
            )

    return Lab


def account_order(self, day):
    entries = self.rows[day]
    page = self.read("directory", roster.identity(entries))
    image = raw(self.lab.rpc("eth_getCode", hx(page[-20:]), "latest"))
    sequence = b"".join(u(i, 2) for i in source.account_order(entries))
    check(
        image == self.lab.directory
        and image.endswith(sequence)
        and self.read("weightsHash", day) == keccak(roster.weights(entries)),
        "wrong registered columns",
    )


def install(self, day, seat):
    previous = self.read("latest")
    entries = self.rows[day]
    self.send(
        "install", day, roster.identity(entries), roster.weights(entries), seat=seat
    )
    self.opened(day)
    check(self.read("latest") == previous, "premature selection")


def envelope(link, weights, memo, start, stop):
    return encode(
        [LINK + "[]", "bytes", "bytes", "uint8", "uint8"],
        [[link], weights, memo, start, stop],
    )


def submit(self, slot, link, seat):
    day = 20746 + slot // 288
    auth = self.read("authorized", day)
    entries = self.rows[day]
    weights = roster.weights(entries)
    word = self.read("latest")
    prior = decode([STATE], word)[0]
    end = self.read("supportedSlot")
    future = self.read("authorized", day + 1)
    root = describe(self.frames[slot - 1])[1]
    check(self.read("observation", root) == ZERO, "unexpected prior publication")
    epoch = slot // 8 + 2
    slots = self.lab.artifacts[NAME]["storageLayout"]["storage"]
    position = next(int(x["slot"]) for x in slots if x["label"] == "observed")

    def tags():
        return [
            raw(
                self.lab.rpc(
                    "eth_getStorageAt",
                    self.lab.addresses[NAME],
                    hx(keccak(encode(["uint64", "uint256"], [e, position]))),
                    "latest",
                )
            )
            for e in range(epoch - 7, epoch - 3)
        ]

    prior_tags = tags()
    scope = keccak(
        encode(
            [
                "address",
                "bytes32",
                "uint32",
                "bytes32",
                "uint64",
                "uint32",
                "bytes32",
                "bytes32",
                "bytes32",
            ],
            [
                self.lab.addresses[NAME],
                self.pin,
                29,
                prior[1],
                num(end),
                day,
                auth,
                keccak(weights),
                keccak(evidence(link)),
            ],
        )
    )

    def unchanged():
        check(
            self.read("observation", root) == ZERO and prior_tags == tags(),
            "tentative observation",
        )
        check(
            self.read("latest") == word
            and self.read("supportedSlot") == end
            and self.read("authorized", day + 1) == future,
            "published tentative state",
        )

    state = b""
    start = 0
    for index, stop in enumerate(self.stops):
        data = envelope(link, weights, state, start, stop)
        actor = seat if (len(self.stops) - index) % 2 else 3 - seat
        if stop == 8:
            self.latest_payload = data
            response = self.send("advance", data, seat=actor)
            if slot >= 576:
                masks = source.eligibility(link, self.rows)["lookback"]
                tags_after = [
                    keccak(
                        encode(
                            ["uint8", "uint256[4]"],
                            [
                                len(entries) // 8,
                                [
                                    (int(bits, 16) >> (256 * i)) % 2**256
                                    for i in range(4)
                                ],
                            ],
                        )
                    )
                    for bits in masks
                ]
                check(tags() == tags_after, "overlap observations")
            return response
        _, events = self.send("prepare", data, seat=actor)
        unchanged()
        check(
            len(events) == 1 and events[0]["address"] == self.lab.addresses[NAME],
            "tentative events",
        )
        event = events[0]
        # Only the mined event is passed to the next caller.
        state = decode(["bytes"], raw(event["data"]))[0]
        tag = keccak(
            encode(["bytes32", "uint8", "bytes32"], [scope, stop, keccak(state)])
        )
        check(
            event["topics"] == [PREPARED, hx(scope), hx(u(stop, 32)), hx(tag)]
            and num(self.read("prepared", tag)) == 1,
            "wrong progress",
        )
        if slot == 5736 and index == 0:

            def reject(message, bad):
                self.refuse(message, "advance", bad, day=day + 1)
                unchanged()

            self.refuse("AlreadyInstalled()", "prepare", data, day=day + 1)
            reject(
                "BadSequence()",
                envelope(link, weights, state[:-1] + bytes([state[-1] ^ 1]), stop, 8),
            )
            reject("BadSequence()", envelope(link, weights, state, stop - 1, 8))
            altered = (*link[:2], link[2] + bytes(1), *link[3:])
            reject("BadSequence()", envelope(altered, weights, state, stop, 8))
            reject("WrongRoster()", envelope(link, weights[:-9], state, stop, 8))
        start = stop
    raise ValueError("no publication")
