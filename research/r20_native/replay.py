"""Verify the replay log against full native frame and observation preimages."""

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h
from reader.codec import check, num
from tools.r19 import native_relay as wire
from tools.r19.native_delivery import FINAL, OPENED, RELAYED, TRANSFER
from tools.r19.shs_cost import STATE, hx, raw

OBS = f"({STATE},uint64,uint64,bytes32)"
REMEMBERED = hx(keccak(f"Remembered(bytes32,bytes32,{OBS})".encode()))
NAME = "R20Relay"
ZERO = bytes(32)


def start_pin(initial):
    typ = wire.START.replace("[18]", f"[{len(initial[4])}]")
    return keccak(encode([typ], [initial]))


def describe(frame):
    data, state = frame[:2]
    end = 422 + 25 * num(data[322:326])
    b = data[4:end]
    slot = num(b[40:48])
    check(
        data[:8] == bytes.fromhex("4103000141010001")
        and end <= min(len(data), 622)
        and num(b[312:316]) == len(data) - end
        and num(b[316:318]) == 1,
        "different header",
    )
    actual = keccak(encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), state]))
    check(actual == b[216:248], "wrong state root")
    fields = h(
        "BlockHeaderFields.v1",
        state[0],
        state[1],
        slot,
        state[2],
        b[56:88],
        b[88:120],
        keccak(b[120:216]),
        b[248:280],
        b[280:312],
        len(data) - end,
        1,
        keccak(b[318:-96]),
    )
    return slot, h("BlockRoot.v1", 1, actual, fields), actual, b[56:88]


def install(lab, clock, pin, initial, lists, frames, *, stops=(), batch=10):
    """Only use with a fresh private Lab and externally pinned inputs."""
    check(
        not lab.addresses
        and not lab.receipts
        and lab.rpc("eth_chainId") == hex(31337)
        and start_pin(initial) == pin
        and 1 <= batch <= 12
        and frames,
        "wrong replay setup",
    )

    def read(method, *args):
        return lab.call(NAME, method, *args)

    def push(method, *args):
        seat = 1 + len(lab.receipts) % 2
        _, logs = lab.push(NAME, method, *args, seat=seat)
        for log in logs:
            check(
                log["transactionHash"] == lab.receipts[-1]["tx"]
                and not log.get("removed")
                and log["address"].lower() == lab.addresses[NAME].lower(),
                "wrong log origin",
            )
        return logs

    def supply(day, expected):
        (log,) = push("openRoster", day, lists[day])
        check(
            log["topics"] == [OPENED, hx(day.to_bytes(32, "big")), hx(expected)],
            "wrong list event",
        )
        check(
            read("authorized", day) == expected and expected != ZERO,
            "not previously authorized",
        )

    lab.push("R20Body", "constructor")
    lab.push(NAME, "constructor", pin, initial, lab.addresses["R20Body"])
    check(read("bootstrap") == pin, "wrong bootstrap")
    observations, authorities, heads = {}, {}, {0: (0, initial[2], b"", b"")}
    current = clock.first_day
    supply(current, initial[-1][11])
    index = 0
    while index < len(frames):
        start = index
        while index < min(start + batch, len(frames)):
            frame = frames[index]
            height = index + 1
            row = describe(frame)
            slot, root, _, parent = row
            day = clock.first_day + slot // clock.slots
            if day != current and index != start:
                break
            if day != current:
                check(
                    day == current + 1 and day in authorities,
                    "no positive old-set authorization",
                )
                current = day
                supply(day, frame[1][11])
            check(frame[1][2] == height and parent == heads[index][1], "wrong branch")
            heads[height] = row
            index += 1
            if index in stops:
                break
        logs = push("relay", frames[start:index])
        seen = start
        pending = None
        final = False
        for log in logs:
            topics = log["topics"]
            tag = topics[0]
            data = raw(log["data"])
            hgt = seen + 1
            slot, head = heads[hgt][:2]
            if tag == REMEMBERED:
                (o,) = decode([OBS], data)
                s, realized, supported, voters = o
                epoch, height = s[3], s[5]
                slot_e, root, state_root, _ = heads[height]
                state = frames[height - 1][1]
                expected = (
                    state[0],
                    root,
                    state_root,
                    epoch,
                    slot_e,
                    height,
                    state[3],
                    state[1],
                    state[-1],
                    state[11],
                    head,
                    20,
                )
                check(
                    s == expected
                    and slot_e <= 8 * epoch < heads[height + 1][0]
                    and realized == supported == slot
                    and voters != ZERO
                    and topics == [tag, hx(root), hx(keccak(data))]
                    and data == encode([OBS], [o])
                    and read("observation", root) == keccak(data),
                    "wrong archived checkpoint",
                )
                check(
                    epoch not in observations and pending is None,
                    "duplicate observation",
                )
                pending = (epoch, root, height, voters)
                observations[epoch] = o
            elif tag == FINAL:
                check(
                    pending is not None
                    and not final
                    and topics
                    == [FINAL, hx(pending[0].to_bytes(32, "big")), hx(pending[1])]
                    and num(data) == pending[2],
                    "different finality event",
                )
                final = True
            elif tag == TRANSFER:
                day, opening = int(topics[1], 16), raw(topics[2])
                check(
                    final
                    and pending[1] == data
                    and day == current + 1
                    and day not in authorities,
                    "wrong handover source",
                )
                old = frames[pending[2] - 1][1]
                activation = (day - clock.first_day) * clock.slots
                check(
                    old[11:14] == (pending[3], opening, activation)
                    and slot < activation
                    and read("authorized", day) == opening,
                    "wrong authority",
                )
                result = decode(
                    ["bytes32", "bytes32", "uint64", "uint64"],
                    read("authorization", day),
                )
                check(result == (data, head, slot, hgt), "wrong recording head")
                authorities[day] = result
            elif tag == RELAYED:
                check(
                    (pending is not None) == final
                    and topics
                    == [
                        tag,
                        hx(hgt.to_bytes(32, "big")),
                        hx(slot.to_bytes(32, "big")),
                        hx(head),
                    ]
                    and not data,
                    "different relayed head",
                )
                pending, final = None, False
                seen = hgt
            else:
                raise ValueError("unexpected event type")
        check(
            seen == index and not pending and read("head") == heads[index][1],
            "wrong terminal head",
        )
    return {"observations": observations, "authorizations": authorities, "heads": heads}
