"""Independently match the packets, authority, sender changes and saved state."""

from eth_abi import encode
from eth_hash.auto import keccak

from research.r20_frames_meter.evidence import publish
from research.r20_large_meter.evidence import ENVELOPE, event, hx, point, word
from research.r20_large_meter.meter import check, m
from research.r20_modules_meter.comparison import ancestry
from research.r20_progress_meter.evidence import FIRST, arguments, result
from research.r20_progress_meter.source import CLOCK, SLOTS
from tools.r19.compact import POINT
from tools.r19.native_relay import FRAME

from .meter import packet
from .native import directories, replay


def binding(case, segment, stops, prior, through):
    (full,), rows, memo, start, _ = packet(*segment[0])
    check(start == 0 and not memo and not any(full[3:5]) and len(full[-1]) == 7, "full packet")
    digest = keccak(encode([ENVELOPE[0]], [(full,)]))
    s = full[0][1]
    ctl = m.raw(segment[0][0]["to"])
    scope = keccak(
        word(int.from_bytes(ctl, "big")) + m.raw(case.bootstrap) + word(35)
        + prior + word(through) + word(FIRST + s[2] // 288)
        + s[11] + keccak(rows) + digest
    )
    marks = []
    previous = 0
    for i, ((row, data), stop) in enumerate(zip(segment, stops, strict=True)):
        (actual,), weights, memo, lo, hi = packet(row, data)
        check(rows == weights and (lo, hi) == (previous, min(stop, 7)), "route")
        if i:
            last = segment[i-1][0]
            check(memo and last["preview"] == row["seat"] and row["preview"] == last["seat"],
                  "standby took over")
            check(actual == (*full[:2], digest, (), (), (full[5][8],), full[-1][lo:]),
                  "partial payload")
            hashes = [keccak(encode([FRAME], [f])) for f in actual[-1]]
            tail = keccak(encode([POINT, POINT, "bytes", "bytes32[]"],
                                 [*actual[:2], actual[5][0], hashes]))
            tag = keccak(scope + word(lo) + keccak(memo) + tail)
            event_row = event(ctl, "Prepared(bytes32,uint8,bytes32,bytes)",
                              [scope, word(lo), tag], encode(["bytes"], [memo]))
            check(last["action"] == "R20Medium.prepare", "partial action")
            result(last, [event_row])
            marks.append(dict(number=last["number"], stop=lo, tag=hx(tag), tail=hx(tail)))
        previous = hi
    return full, rows, dict(scope=hx(scope), digest=hx(digest), marks=marks,
                            finish=segment[-1][0]["number"])


def history(case, doc, frames, initial, bills=None):
    roster, rows = directories(case, frames, bills)
    race = doc["profile"] == "race"
    selected = [(r,d) for r,d in frames if r["accepted"] and r["action"].split(".")[-1]
                in ("prepare", "handover", "advance", "catchUp")]
    stops = doc["stops"]
    width = len(stops)
    check(len(selected) == 22 * width, "expected windows")
    prior, authority, old = initial[2], initial[-1][11], 0
    checks = []
    for j, (slot, step) in enumerate(zip(SLOTS, doc["frontiers"], strict=True)):
        day = FIRST + j
        segment = selected[j*width:(j+1)*width]
        full, weights, record = binding(case, segment, stops, prior, old + 22 if old else 0)
        row, data = segment[-1]
        action = "advance" if race and j in (0, 21) else "catchUp" if j == 21 else "handover"
        check(row["action"] == "R20Medium." + action, "finish")
        ctl = m.raw(row["to"])
        s = full[0][1]
        root, state = point(full[0])
        table, installed = roster[day]
        check(authority == table.root == s[11] and installed == weights
              and table.header[3:] == tuple(step["tally"][1:]), "roster")
        check(s[0] == initial[-1][0] and s[-1] == initial[4][s[1]-1]
              and s[2] == slot == 8*s[4] and s[3] == 1000*(CLOCK + slot*300)
              and step["from"] == old and step["published"] == (6064 if j == 21 else 264 if race else 0),
              "roots and clock")
        ancestry(full[2], old, prior, s)
        target, last, credits, chosen = replay(full, day, rows, step)
        check([hx(x) for x in (root, target, last)] ==
              [step[k] for k in ("root", "target", "support")], "native endpoints")
        point_data = (s[0], root, state, s[4], slot, s[2], s[3], s[1], s[16], s[11], target, 35)
        logs = [
            event(ctl, "Realized(uint64,bytes32,bytes32,bytes32)", [word(s[4]), root],
                  point(full[1])[0] + target),
            event(ctl, "Supported(uint64,bytes32,bytes32,uint64,uint64,uint64,uint64,uint64)",
                  [word(s[4]+2), target, last], word(slot+22) + b"".join(word(v) for v in step["tally"])),
        ]
        if j < 21:
            check(s[12] != bytes(32), "next authority")
            logs.append(event(ctl, "Authorized(uint32,bytes32,bytes32)",
                              [word(day+1), s[12], root], b""))
        if action == "handover":
            logs.append(event(ctl, "Handover(uint32,bytes32,bytes32)",
                              [word(day+1), root, s[12]], b""))
            result(row, logs)
        else:
            if action == "catchUp":
                payload, path = arguments(action, data)
                ancestry(path, 0, initial[2], s)
                check(step["proof"] == hx(keccak(path)) and len(path) == 583, "public ancestry")
                control = [arguments(r["action"].split(".")[-1], d) for r,d in frames[-6:]]
                check(control == [(payload,), (payload,), (payload, bytes([1,0])),
                                  (payload, path[:-1]), (payload, path), (payload, path)], "exit controls")
            publish(doc, row, point_data, logs)
        if race and j == 20:
            (fix,) = [(r,d) for r,d in frames if r["accepted"] and r["action"] == "R20Medium.publishFix"]
            fields, proof = arguments("publishFix", fix[1])
            check(fields == s and len(proof) == 583, "intervening publication")
            ancestry(proof, 264, m.raw(checks[0]["root"]), fields)
            publish(doc, fix[0], point_data, [])
        record.update(slot=slot, root=hx(root), target=hx(target), last=hx(last),
                      roster=hx(authority), credits=credits, tally=step["tally"], primaries=chosen)
        checks.append(record)
        prior, authority, old = root, s[12], slot
    return checks


def storage(report, doc, checks, initial):
    race = doc["profile"] == "race"
    states = report["state"]
    final = checks[-1]
    fix = next((r["number"] for r in doc["receipts"] if
                r["accepted"] and r["action"] == "R20Medium.publishFix"), None)
    check(set(states) == {"before", *(str(r["number"]) for r in doc["receipts"]
                                     if r["number"] > report["empty"][-1])}, "snapshot range")
    for key, record in states.items():
        n = 0 if key == "before" else int(key)
        public = 6064 if n >= final["finish"] else (6024 if n >= fix else 264) if race else 0
        active = 6064 if n >= final["finish"] else 6024
        check(record["authority"] == final["roster"] and int(record["lastHeight"],16) == public
              and int(record["supportedSlot"],16) == active+22, "head and support")
        for mark in final["marks"]:
            check(record["tag" + str(mark["stop"])] ==
                  (mark["tag"] if n >= mark["number"] else hx(bytes(32))), "saved work")
        roots = {0:hx(initial[2]), **{c["slot"]:c["root"] for c in checks}}
        check(record["published"] == roots[public] and record["accepted"] == roots[active], "head roots")
        for p in doc["publications"]:
            check(record[str(p["to"])] == (p["commitment"] if p["to"] <= public else hx(bytes(32))),
                  "observation")


if __name__ == "__main__":
    from .source import CASES, inputs
    from research.r20_large_meter.meter import priority

    priority()
    for label in CASES:
        case, doc, frames, _, initial = inputs(label)
        checks = history(case, doc, frames, initial)
        print(label, len(checks), checks[-1]["credits"], flush=True)
