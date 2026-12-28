"""V36 direct-only bindings for the same immutable meter and independent V35 evidence checks."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

from eth_abi import encode
from eth_hash.auto import keccak

from research.r20_frames_meter.evidence import publish
from research.r20_large_meter.evidence import ENVELOPE, SCHEMA, event, hx, point, read, word
from research.r20_large_meter.meter import LIMIT, NAMES, USERS, check, m, priority
from research.r20_modules_meter.comparison import ancestry
from research.r20_progress_meter import slots
from research.r20_progress_meter.evidence import FIRST, arguments, result
from research.r20_progress_meter.source import CLOCK, SLOTS, Case

from . import audit, meter
from .native import directories, replay
from .source import BUILDS, OUT, checked

PINS = {
    "unit1024": (
        1024, "one1024", "21d611ad6e7290fba6f4809cb670a32305afc2c92dd33165311b62252242bfdb",
        "051f97f8871781485cc568b8a75b153616e442d69a89b4308336a20a7ea0bee0",
        "7781ec0339103b5c38aaf1993f33977316f733da903f416fe655bdf4aecc4a58",
        "e351413ef9960ebfb197acc01fa1d08c0a9b828aa1ee07e373a0fdb2ba168a1c",
        "split1024", "41d9d90721f6f91fcc5a1d4da4127a286d4f227ae9f83313586dffca77e0563d",
    ),
    "unit256": (
        256, "direct256", "35911a5fd31f0931b91d62f16226ba5af1bcf4574994604a6b5e21e4ef395161",
        "e1feb154dae474286eb72dd4e69f51baec46405da95730155ff98fde6f80aa6d",
        "12195ac32dd568e590b3ee436a0292169a93f613f7baf733800b270e0f0b8fbb",
        "e72a8bb80e6adfd4483797575719cb406f287fcb8a600b275d35af543e6af7b7",
        "direct256", "9589591ce17b50ae0ca733b70c0e0188162fd72dbc7745ddd219bed68a381e67",
    ),
}


def baseline(label):
    prior, pin = PINS[label][-2:]
    data = json.loads(checked(OUT, prior + ".audit.json", pin))
    return data, json.loads(checked(OUT, prior + ".result.json", data["result"]))


def inputs(label):
    count, run, build, artifact, summary_pin, source, *_ = PINS[label]
    base = m.BASE / "unit36"
    folder = base / run / "reuse"
    boot = BUILDS[count][2]
    case = Case(count, label, source, f"unit36/c{count}", build, boot, artifact, summary_pin)
    spec = json.loads(checked(m.BASE / case.build, "build.json", build))
    summary = json.loads(checked(folder.parent, "summary.json", summary_pin))
    doc = json.loads(checked(folder, "run.json", source))
    versions = Path(__file__).resolve().parents[1] / "r20_catchup/unit.json"
    check(json.loads(versions.read_bytes())[str(count)] == build
          and spec["seats"] == count and doc["version"] == spec["version"] == 36
          and spec["bootstrap"] == boot and spec == summary["build"]
          and summary["stops"] == doc["stops"] == [8] and doc["profile"] == "reuse"
          and summary["cases"]["reuse"] == dict(receipts=source, publications=doc["publications"],
                                                  **doc["costs"]), "direct profile")
    check(doc["runtime"] == {k: "0x" + spec["sizes"][k]["runtime"] for k in NAMES}
          and keccak(b"".join(m.raw(doc["runtime"][k]) for k in NAMES[:-1])).hex()
          == spec["modules"], "module hash")
    prior, previous = baseline(label)
    check(prior["program"] == m.REV and prior["bootstrap"] == boot
          and len(doc["receipts"]) == 72 + count // 32
          and sum(r["accepted"] for r in doc["receipts"]) == 59 + count // 32
          and [s["slot"] for s in doc["frontiers"]] == list(SLOTS), "size")
    frames, gaps = [], []
    nonce = [0] * len(USERS)
    clock = CLOCK
    for i, r in enumerate(doc["receipts"]):
        actor, new = r["seat"], i < len(NAMES)
        check(actor in range(3) and r["sender"] == USERS[actor] and r["nonce"] == nonce[actor]
              and r["accepted"] == (r["refused"] is None)
              and (actor == 0) == new == (r["contract"] is not None)
              and r["preview"] == (3-actor if r["accepted"] and not new else None), "agency")
        nonce[actor] += 1
        n = i + len(gaps) + 1
        method = r["action"].split(".")[-1]
        if (method == "handover" and r["accepted"]) or method == "advance":
            slot = SLOTS[len(gaps)]
            check(0 <= r["timestamp"] - CLOCK - 300*(slot+22) - 60 <= 2, "support time")
            gaps.append(n)
            n += 1
        check(n == r["number"] and r["timestamp"] >= clock and r["dataFile"] == f"{n}.bin", "clock")
        clock = r["timestamp"]
        data = checked(folder, r["dataFile"], r["sha256"])
        check(len(data) == r["size"] <= 125000 and hx(keccak(data)) == r["calldata"]
              and len(data)-data.count(0) == r["nonzero"] and 0 < r["gas"] <= LIMIT, "payload")
        if new:
            name = NAMES[i]
            item = spec["sizes"][name]
            length = item["sizes"][0]
            check(r["accepted"] and not r["to"] and r["action"] == name + ".constructor"
                  and r["returnHash"] == doc["runtime"][name]
                  and len(data) == length + (2016 if i == 13 else 0)
                  and keccak(data[:length]).hex() == item["creation"], "deployment")
        else:
            check(r["to"] == frames[13][0]["contract"] and r["action"] == "R20Medium."+method
                  and method != "prepare", "controller")
            if method in ("handover", "advance", "catchUp"):
                (link,), weights, memo, start, stop = meter.packet(r, data)
                check((start, stop) == (0, 7) and not memo and len(link[-1]) == 7
                      and not link[3] and not link[4] and len(weights) == 9*count, "single call")
            if count == 256:
                old = previous["calls"][i]
                check((old["name"], old["origin"], old["inputKeccak"], old["nonce"], old["refused"])
                      == (r["action"], r["sender"], r["calldata"], r["nonce"], r["refused"]),
                      "V35 direct input")
        frames.append((r,data))
    digest, initial, *addresses = read(SCHEMA, frames[13][1][-2016:])
    check(digest.hex() == boot and digest == keccak(encode([SCHEMA[1]], [initial]))
          and addresses == [r["contract"] for r,_ in frames[:3]] and len(gaps) == 22
          and frames[-2][1] == frames[-1][1] and frames[-1][0]["refused"] == "BadSequence()",
          "anchor or endpoint")
    return case, doc, frames, gaps, initial


def history(case, doc, frames, initial, bills=None):
    old, _ = baseline(case.run)
    by_day, rows = directories(case, frames, bills)
    accepted = [(r,d) for r,d in frames if r["accepted"] and
                r["action"] in ("R20Medium.handover", "R20Medium.catchUp")]
    prior, authority, previous = initial[2], initial[-1][11], 0
    reports = []
    for j, (slot, (r,d), step, ref) in enumerate(
        zip(SLOTS, accepted, doc["frontiers"], old["checks"], strict=True)
    ):
        day = FIRST + j
        (link,), weights, *_ = meter.packet(r, d)
        native, packed = by_day[day]
        s = link[0][1]
        root, state = point(link[0])
        check(s[0] == initial[-1][0] and s[-1] == initial[4][s[1]-1]
              and s[2] == slot == 8*s[4] and s[3] == 1000*(CLOCK + slot*300)
              and step["from"] == previous and step["published"] == (6064 if j == 21 else 0),
              "clock and chain")
        check(weights == packed and authority == native.root == s[11]
              and tuple(step["tally"][1:]) == native.header[3:], "table")
        ancestry(link[2], previous, prior, s)
        target, last, credited, chosen = replay(link, day, rows, step)
        digest = keccak(encode([ENVELOPE[0]], [(link,)]))
        report = dict(slot=slot, root=hx(root), target=hx(target), last=hx(last),
                      roster=hx(authority), credits=credited, primaries=chosen,
                      tally=step["tally"], digest=hx(digest))
        check(all(ref[k] == v for k,v in report.items()) and
              [report["root"], report["target"], report["last"]] ==
              [step["root"], step["target"], step["support"]], "V35 native identity")
        ctl = m.raw(r["to"])
        logs = [
            event(ctl, "Realized(uint64,bytes32,bytes32,bytes32)", [word(s[4]), root],
                  point(link[1])[0] + target),
            event(ctl, "Supported(uint64,bytes32,bytes32,uint64,uint64,uint64,uint64,uint64)",
                  [word(s[4]+2), target, last], word(slot+22) + b"".join(word(v) for v in step["tally"])),
        ]
        if j == 21:
            packet, path = arguments("catchUp", d)
            ancestry(path, 0, initial[2], s)
            check(len(path) == 583 and step["proof"] == hx(keccak(path)), "public history")
            check([arguments(row["action"].split(".")[-1], body) for row,body in frames[-6:]]
                  == [(packet,), (packet,), (packet, bytes([1,0])), (packet,path[:-1]),
                      (packet,path), (packet,path)], "exit controls")
            selected = (s[0], root, state, s[4], slot, s[2], s[3], s[1], s[16], s[11], target, 36)
            publish(doc, r, selected, logs)
        else:
            check(s[12] != bytes(32) and r["action"] == "R20Medium.handover", "next roster")
            logs.extend([
                event(ctl, "Authorized(uint32,bytes32,bytes32)", [word(day+1), s[12], root], b""),
                event(ctl, "Handover(uint32,bytes32,bytes32)", [word(day+1), root, s[12]], b""),
            ])
            result(r, logs)
        reports.append(dict(report, finish=r["number"], marks=[]))
        prior, authority, previous = root, s[12], slot
    return reports


def artifact(root, path, pin):
    check(path == "lab/work/foundry-out/R20Medium.sol/R20Medium.json" and
          root in (m.BASE / "unit36/c1024", m.BASE / "unit36/c256"), "layout")
    item = root / path
    return checked(item.parent, item.name, pin)


def main(command, label, *args):
    priority()
    check(label in PINS, "direct profile")
    # Only path/profile bindings are local. The meter, limits and receipt checks stay fixed.
    with patch.multiple(slots, ROOT=m.BASE, checked=artifact), patch.object(meter, "inputs", inputs), \
         patch.multiple(audit, inputs=inputs, history=history):
        if command == "preflight":
            case, doc, frames, _, initial = inputs(label)
            history(case, doc, frames, initial)
            print(label, case.source, len(frames), list(meter.keys(case, doc, frames)))
        elif command == "run":
            meter.replay(label)
        elif command == "audit":
            audit.audit(label, *args)
        else:
            raise ValueError("choose preflight, run or audit")


if __name__ == "__main__":
    main(*sys.argv[1:])
