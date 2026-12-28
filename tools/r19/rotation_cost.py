"""Cost the frozen Trial 03 transition on a fresh, unforked local Prague chain.

The input is the public synthetic Validator export. All participants in local
transactions use Anvil's builtin accounts. No wallet or RPC input is accepted.
The setup, successful updates, reads and intentionally refused calls are billed
separately. No production authority, activation or economics are implied.
"""

import argparse
import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import blob, check, parse

from . import rotation_frames as frames
from . import rotation_links, shs_frames
from . import rotation_prefix as prefix
from . import shs_cost as shs
from .annual_cost_local import artifact
from .daily_cost import chain, hx
from .sepolia import ROOT, calldata, raw
from .shs_fixture import tagged
from .shs_link_cost import ENDORSED

FIXTURES = ROOT / "fixtures/r19/shs"
DIGESTS = {
    **prefix.OUTPUTS,
    "suffix": "bfae691c68715f353a8c42e6d9212cbf6ad758541dd1c10fedb04da42de75faf",
    "day2": "e80ad2d53122644eccfbedcd1c612dcc80a63135ebc75564fc9dfbee7dc43565",
}
INIT_SHA = "b650aff7368fbf37de4dd72d8d2828e10326a4421df7d2b3443a3b18e8be3d0f"
LINK_SHA = "f2cba2f4dd75f01dc772b6f16a9094820f539a8f01c43b5e1d8aa785ca4146fc"
PLAN = tagged("6529.RegisteredShsWindow.v1", ["bytes32"] * 2, [prefix.ANCHOR, prefix.CONFIG])
REPLAY_PIN = tagged("6529.RotationReplay.v1", ["bytes32"], [PLAN])
RELAY = "RotationRelay"
LINK = "RotationLink"
OPENINGS = "RotationOpenings"
ROSTER = "RotationRoster"
DUTIES = "RotationDuties"
FACTS = "StateFacts"
CACHED = hx(keccak(b"Cached(bytes32,uint32,uint32)"))
CARRIED = hx(keccak(b"Carried(uint64,uint32,uint64,uint64)"))
QUALIFIED = hx(keccak(b"Qualified(bytes32,bytes32)"))
FIXES = (264, 552)
SWITCH = frames.SWITCH


def fixture(name):
    return shs.fixed(FIXTURES / (name + "-03.abi"), DIGESTS[name])


def batches():
    # End on the last old-day parent before installing day two. Isolate the
    # cross-day vote at 576, then end each batch immediately after an epoch step.
    return (
        [(i, i + 7) for i in range(frames.FIRST, SWITCH, 8)]
        + [(SWITCH, SWITCH)]
        + [(i - 7, i) for i in range(SWITCH + 8, frames.LAST + 1, 8)]
    )


@dataclass
class Trial:
    data: dict
    start: tuple
    blocks: tuple
    prior: tuple
    peaks: tuple
    setups: tuple
    frames: tuple
    claims: dict
    checkpoints: dict
    view: bytes
    init: bytes

    @property
    def rows(self):
        return self.data["suffix"]["blocks"]

    def row(self, slot):
        check(frames.FIRST <= slot <= frames.LAST, "outside signed trial")
        return self.rows[slot - frames.FIRST]


def read(source):
    data = frames.load(source)
    for name in ("states", "rosters"):
        data[name] = parse(prefix.fixed(source / (name + ".json")))
    signed = data["suffix"]
    check(
        signed["synthetic"] is True
        and signed["rotation"] == data["rotation"]
        and blob(signed["prefix_pin"]) == prefix.PROFILE
        and signed["votes"] == 240
        and signed["signed"] == 898,
        "different trial source",
    )
    start, _, incoming, blocks = decode(prefix.LAYOUT, fixture("prefix"))
    prior, peaks = decode(prefix.PRIOR, fixture("prior"))
    setups = tuple(decode([prefix.SETUP], fixture(f"day{i}"))[0] for i in (1, 2))
    batch, old, new = decode(frames.SUFFIX, fixture("suffix"))
    check(
        prefix.preflight(prefix.fixed(source / "profile.json")) == start and len(blocks) == 287,
        "different bootstrap",
    )
    day1, view = prefix._enrollment(
        blocks, data["states"], data["handover"], data["manifest"], data["rosters"][1]
    )
    rotation = data["rotation"]
    auth = rotation["authorization"]
    day2 = prefix.setup(
        data["second-manifest"], rotation["rosters"][1], auth["nextRosterProof"], auth["stateProof"]
    )
    check(
        setups == (day1, day2) and incoming == day1[2] and data["second-manifest"] == rotation["manifest"],
        "different duty inputs",
    )
    frames._rotation(incoming, day2[2])
    check(
        incoming[2][3] == blob(rotation["removed"]) and incoming[0][3] == blob(rotation["increased"]),
        "different roster transition",
    )
    rows = signed["blocks"]
    check(
        len(batch) == len(rows) == 329 and blob(rows[0]["parent"]) == prefix.HEAD,
        "different trial length or branch",
    )
    for i, (f, r) in enumerate(zip(batch, rows, strict=True), frames.FIRST):
        check(f[0][2] == r["slot"] == r["height"] == i and shs_frames.frame(r) == f, "different signed frame")
    claims = {552: old, 584: new}
    for height, proof in claims.items():
        check(
            proof == blob(rows[height - frames.FIRST]["proofs"]["nic"]["state_proof"], None),
            "different NIC proof",
        )
    checkpoints = {s[2]: s for s, _ in prior}
    checkpoints.update({f[0][2]: f[0] for f in batch})
    trial = Trial(
        data,
        start,
        blocks,
        prior,
        peaks,
        setups,
        batch,
        claims,
        checkpoints,
        view,
        shs.fixed(ROOT / "fixtures/r19/lean-xmss/init.bin", INIT_SHA),
    )
    check_participation(trial)
    return trial


class _Artifacts(dict):
    def __setitem__(self, name, item):
        # solc omits a constructor ABI for the empty default constructor.
        # Encoding the empty argument list appends nothing to the raw creation code.
        if name in (ROSTER, OPENINGS) and not any(row["type"] == "constructor" for row in item["abi"]):
            item = {**item, "abi": [*item["abi"], {"type": "constructor", "inputs": []}]}
        super().__setitem__(name, item)


def require_fit(name, item, args):
    """Check normal chain limits with constructor arguments included."""
    init = len(raw(calldata(item, "constructor", *args)))
    runtime = len(raw(item["deployedBytecode"]["object"]))
    check(
        0 < init <= 49152 and 0 < runtime <= 24576,
        f"{name} exceeds Prague deployment limits ({init} init bytes, {runtime} runtime bytes)",
    )
    return init, runtime


class Meter(shs.Lab):
    def __init__(self, rpc, out):
        super().__init__(rpc, out)
        self.artifacts = _Artifacts()
        self.stage = "prefix"

    def push(self, name, method, *args, **kwargs):
        if method == "constructor":
            compiled = _Artifacts()
            compiled[name] = artifact(self.out, name, name)
            expected = require_fit(name, compiled[name], args)
        reply, logs = super().push(name, method, *args, **kwargs)
        receipt = self.receipts[-1]
        receipt["stage"] = self.stage
        receipt["floor"] = 21000 + 10 * (receipt["size"] + 3 * receipt["nonzero"])
        if method == "constructor":
            check((receipt["size"], len(reply)) == expected, "different deployed sizes")
            receipt["runtimeBytes"] = len(reply)
            receipt["runtimeKeccak"] = hx(keccak(reply))
        check(receipt["gas"] >= receipt["floor"], "below Prague input floor")
        if name in (ROSTER, OPENINGS) and method == "constructor":
            code = raw(self.artifacts[name]["bytecode"]["object"])
            check(receipt["calldata"] == hx(keccak(code)), "different helper creation code")
        return reply, logs

    def attach(self, controller, target, getter):
        addr = decode(["address"], self.call(controller, getter))[0]
        check(raw(self.rpc("eth_getCode", addr, "latest")) and target not in self.artifacts, "absent helper")
        self.addresses[target] = addr
        self.artifacts[target] = artifact(self.out, target, target)

    def number(self, name, method, *args):
        return int.from_bytes(self.call(name, method, *args), "big")


def bootstrap(lab, t):
    prefix.replay(lab, t.start, t.data["rosters"], t.blocks, t.data["states"], t.data["handover"], t.view)
    check(lab.call("BlsWindow", "plan") == PLAN, "different old consensus plan")
    lab.stage = "sharedContracts"
    lab.push("NativeShs", "constructor", t.init)
    lab.push(ROSTER, "constructor")
    return tuple(lab.addresses[n] for n in ("BlsWindow", "NativeShs", ROSTER))


def application(lab, t, name, pin, version):
    lab.attach(name, DUTIES, "duties")
    check(
        lab.call(name, "bootstrap") == pin
        and decode(["address"], lab.call(DUTIES, "controller"))[0] == lab.addresses[name],
        "wrong native controller",
    )
    check_latest(lab, t, name, version, 264)
    lab.stage = "readerContract"
    lab.push(FACTS, "constructor", lab.addresses[name], pin)


def check_latest(lab, t, name, version, height, reply=None):
    raw_state = lab.call(name, "latest")
    check(reply is None or reply == raw_state, "simulation and accepted result disagree")
    end = decode([shs.STATE], raw_state)[0]
    root = blob((t.data["states"][height] if height < frames.FIRST else t.row(height))["root"])
    shs.check_snapshot(end, t.checkpoints[height], root, version)
    return end


def check_roster(lab, t, which, logs):
    (day, roster, grants), _, entries, _, _ = t.setups[which]
    manifest = t.data[("manifest", "second-manifest")[which]]
    ids = tuple(row[3] for row in entries)
    weights = tuple(row[-1] for row in entries)
    total = sum(weights)
    check(
        lab.call(DUTIES, "roster", day) == roster
        and lab.call(DUTIES, "manifest", day) == blob(manifest["manifest_pin"])
        and lab.number(ROSTER, "dayOf", roster) == day
        and decode(["bytes32[]"], lab.call(ROSTER, "ids", roster))[0] == ids
        and decode(["uint64", "uint64", "uint64", "bool"], lab.call(ROSTER, "weights", roster))
        == (total, total, 0, True)
        and lab.number(ROSTER, "accountCount", roster) == len(set(row[0] for row in entries))
        and tuple(g[0] for g in grants) == ids
        and all(lab.number(ROSTER, "activeWeight", roster, i) == w for i, w in enumerate(weights)),
        "wrong installed list, manifest or weights",
    )
    receipt = lab.receipts[-1]
    cached = [e for e in logs if e["address"] == lab.addresses[ROSTER]]
    check(
        len(cached) == 1
        and cached[0]["transactionHash"] == receipt["tx"]
        and cached[0]["blockHash"] == receipt["block"]
        and not cached[0]["removed"]
        and cached[0]["topics"] == [CACHED, hx(roster), hx(day.to_bytes(32, "big"))]
        and raw(cached[0]["data"]) == len(ids).to_bytes(32, "big"),
        "wrong list cache event",
    )
    receipt.update(
        day=day,
        roster=hx(roster),
        keys=list(map(hx, ids)),
        weights=weights,
        manifest=manifest["manifest_pin"],
        parent=manifest["parent"],
        registrationHeight=FIXES[which],
        registrationRoot=hx(prefix.FIX) if not which else t.row(552)["root"],
        events=[dict(address=e["address"], topics=e["topics"], data=e["data"]) for e in logs],
    )


def install(lab, t, which, name=RELAY):
    day = prefix.FIRST + which
    height = FIXES[which]
    seat = 1 + which
    version = 4 if name == RELAY else 5
    end = check_latest(lab, t, name, version, height)
    check(
        (lab.number(RELAY, "height") == 287 + 288 * which if name == RELAY else which == 0)
        and lab.call(DUTIES, "roster", day) == shs.ZERO
        and end[7] == which + 1,
        "wrong activation checkpoint",
    )
    lab.stage = ("firstRoster", "secondRoster")[which]
    reply, logs = lab.push(name, "install", t.setups[which], seat=seat, preview=3 - seat)
    check(not reply and len(logs) == 1, "unexpected installation result")
    check_roster(lab, t, which, logs)
    check_latest(lab, t, name, version, height)
    if which:
        winner = lab.receipts[-1]
        lab.stage = "duplicateInstall"
        lab.push(RELAY, "install", t.setups[which], seat=3 - seat, refused="WrongHandover()")
        check(
            winner["calldata"] == lab.receipts[-1]["calldata"]
            and winner["sender"] != lab.receipts[-1]["sender"],
            "different install retry",
        )
        check_latest(lab, t, RELAY, 4, height)


def read_nic(lab, t, height):
    root = blob(t.row(height)["root"])
    lab.stage = f"nic{height}"
    value, events = lab.push(FACTS, "value", root, shs.NIC, t.claims[height], seat=1)
    check(
        not events
        and decode(["bool", "bytes"], value)
        == (True, bytes.fromhex("07040001") + (36).to_bytes(16, "big") + (1).to_bytes(8, "big")),
        "wrong NIC total",
    )
    lab.receipts[-1].update(root=hx(root), height=height, nic=36, raters=1, key=hx(shs.NIC))
    if height == 584:
        lab.stage = "staleNic"
        lab.push(FACTS, "value", root, shs.NIC, t.claims[552], seat=2, refused="WrongBlock()")


def voters(t, epoch, until):
    which = int(epoch >= 72)
    entries = t.setups[which][2]
    indices = []
    for slot in range(epoch * 8 + 1, min(epoch * 8 + 9, until + 1)):
        for vote in t.row(slot)["votes"]:
            i = vote["index"]
            check(
                vote["slot"] == slot - 1
                and i not in indices
                and blob(vote["duty"]["key_id"]) == entries[i][3]
                and blob(vote["roster_root"]) == t.setups[which][0][1],
                "different vote assignment",
            )
            indices.append(i)
    return sum(1 << i for i in indices), sum(entries[i][-1] for i in indices)


def check_participation(t):
    signed = t.data["suffix"]
    check(
        signed["absent"] == dict(epoch=38, index=5, slot=311, still_justified=True)
        and voters(t, 38, 312) == (31, 88000)
        and not t.row(312)["votes"]
        and t.row(312)["before"]["current_weight"] == 88000,
        "wrong missing duty",
    )
    old, new = [setup[2] for setup in t.setups]
    (vote,) = t.row(576)["votes"]
    check(
        voters(t, 71, 575) == (55, 90000)
        and voters(t, 71, 576) == (63, 106500)
        and voters(t, 72, 576) == (0, 0)
        and vote["index"] == 3
        and vote["duty"]["leaf"] == 287
        and old[3][3] == new[2][3]
        and old[3][-1] == 16500
        and new[3][-1] == 17500
        and t.data["rotation"]["lateAccounting"]
        == dict(beforeOld=90000, oldCarried=16500, previousAfter=106500, currentAfter=0),
        "wrong old-day credit",
    )


def participation(lab, t):
    weights = {}
    for epoch in range(36, 77):
        mask, total = voters(t, epoch, frames.LAST)
        entries = t.setups[int(epoch >= 72)][2]
        check(
            lab.number(RELAY, "participation", epoch) == mask
            and all(
                lab.number(RELAY, "seen", epoch, e[3]) == ((mask >> i) & 1) for i, e in enumerate(entries)
            ),
            "different native voter set",
        )
        weights[str(epoch)] = total
    check(
        weights == t.data["rotation"]["weightByTarget"] and weights["38"] == 88000,
        "different included duty weights",
    )
    check(
        all(lab.number(RELAY, "proposerMask", epoch) == 0 for epoch in range(72, 77))
        and lab.number(RELAY, "proposerMask", 77) == 31,
        "different retained proposer mask",
    )
    return weights


def duty_counts(t, *windows):
    # Count submitted frame occurrences. The two final direct packets each
    # include h608, which incurs two sets of checks.
    rows = [f for a, b in windows for f in t.frames[a - frames.FIRST : b - frames.FIRST + 1]]
    votes = sum(bool(f[6]) for f in rows)
    return dict(windows=windows, frames=len(rows), votes=votes, signatures=2 * len(rows) + votes)


def evidence(t, first, last):
    return encode([shs.FRAME + "[]"], [t.frames[first - frames.FIRST : last - frames.FIRST + 1]])


def linear_events(lab, t, first, last, reply, logs):
    row = t.row(last)
    target = row["after"]["finalized"]
    end = check_latest(lab, t, RELAY, 4, 8 * target["epoch"], reply)
    check(
        (end[3], end[1]) == shs.point(target)
        and lab.number(RELAY, "height") == last
        and lab.call(RELAY, "head") == blob(row["root"])
        and lab.call(RELAY, "mix") == blob(row["mix"])
        and lab.call(RELAY, "finality") == encode([shs.FFG], [shs.finality(row)]),
        "different head or finality",
    )
    check(
        lab.call(RELAY, "announced") == (shs.ZERO if last < 552 else t.setups[1][0][1]),
        "different next list announcement",
    )
    rows = t.rows[first - frames.FIRST : last - frames.FIRST + 1]
    # The isolated h576 packet carries only the old h575 duty.
    duty_day = int(first > SWITCH)
    check(all(int(v["slot"] >= SWITCH) == duty_day for r in rows for v in r["votes"]), "mixed vote windows")
    weights = [e[-1] for e in t.setups[duty_day][2]]
    view = SimpleNamespace(addresses={"ShsRelay": lab.addresses[RELAY]}, receipts=lab.receipts)
    shs.checked_events(view, logs, rows, weights, end)
    receipt = lab.receipts[-1]
    receipt.update(
        first=first,
        last=last,
        root=hx(end[1]),
        finalized=end[5],
        rule=end[7],
        head=row["root"],
        state=hx(end[2]),
        roster=hx(end[9]),
        history=hx(end[10]),
        dutyCounts=duty_counts(t, (first, last)),
    )
    if first == 312:
        check(
            lab.number(RELAY, "participation", 38) == 31 and voters(t, 38, last) == (31, 88000),
            "different absent voter",
        )
    if last == 575:
        check(
            lab.number(RELAY, "participation", 71) == 55 and row["after"]["current_weight"] == 90000,
            "different pre-switch participation",
        )
    if last == 576:
        check(
            lab.number(RELAY, "participation", 71) == 63
            and lab.number(RELAY, "participation", 72) == 0
            and row["after"]["previous_weight"] == 106500
            and row["after"]["current_weight"] == 0,
            "different carried participation",
        )
        receipt["late"] = t.data["rotation"]["lateAccounting"]
    return end


def linear(lab, t):
    contracts = bootstrap(lab, t)
    lab.stage = "relayContract"
    lab.push(RELAY, "constructor", *contracts, REPLAY_PIN, t.prior, t.peaks)
    application(lab, t, RELAY, REPLAY_PIN, 4)
    install(lab, t, 0)
    for i, (first, last) in enumerate(batches()):
        if first == 576:
            check(lab.call(DUTIES, "roster", prefix.FIRST + 1) == shs.ZERO, "premature activation")
            lab.stage = "withoutSecondRoster"
            lab.push(RELAY, "advance", evidence(t, 576, 576), seat=1, refused="WrongHandover()")
            check_latest(lab, t, RELAY, 4, 552)
            install(lab, t, 1)
        data = evidence(t, first, last)
        lab.stage = (
            "to552" if last <= 575 else ("to584" if last <= 600 else ("to592" if last == 608 else "to600"))
        )
        reply, logs = lab.push(RELAY, "advance", data, seat=1 + i % 2, preview=2 - i % 2)
        end = linear_events(lab, t, first, last, reply, logs)
        if last in (575, 600):
            lab.stage = f"duplicate{end[5]}"
            shs.repeat(lab, RELAY, data, "WrongSuccessor()", reply)
            read_nic(lab, t, end[5])
    check(
        end[5] == 600 and shs.point(t.data["rotation"]["lastFinal"]) == (end[3], end[1]),
        "wrong last checkpoint",
    )
    return participation(lab, t)


def packets():
    packed = shs.fixed(FIXTURES / "links-03.abi", LINK_SHA)
    starts, epochs, data = decode(rotation_links.RUNS, packed)
    check(
        tuple(zip(starts, epochs, strict=True)) == rotation_links.CASES and [p[0] for p in data] == [1, 2, 3],
        "wrong ordered direct links",
    )
    return tuple(zip(starts, epochs, data, strict=True))


def codehash(lab, name):
    deployed = raw(lab.rpc("eth_getCode", lab.addresses[name], "latest"))
    check(
        deployed and deployed == raw(lab.artifacts[name]["deployedBytecode"]["object"]),
        "wrong helper runtime",
    )
    return keccak(deployed)


def direct_events(lab, t, previous, epoch, data, reply, logs):
    height = epoch * 8
    end = check_latest(lab, t, LINK, 5, height, reply)
    e = t.row(height)
    target = t.row(height + 16)
    # The first proof ends at h575. No second-day signature can authorize day two.
    last = 575 if height == 552 else height + 24
    support = target["before"]["current_weight"]
    endorsing = t.row(last)["after" if last == 575 else "before"]["current_weight"]
    check(
        target["after"]["finalized"] == dict(epoch=epoch, root=e["root"])
        and (support, endorsing) == {552: (89000, 90000), 584: (73500, 73500), 592: (73500, 71500)}[height],
        "different native transition totals",
    )
    receipt = lab.receipts[-1]
    for i, log in enumerate(logs):
        check(
            not log["removed"]
            and log["transactionHash"] == receipt["tx"]
            and log["blockHash"] == receipt["block"]
            and int(log["logIndex"], 16) == i,
            "wrong direct log header",
        )
    expected = []
    check(
        lab.call(LINK, "transition") == (shs.ZERO if height == 552 else blob(t.row(576)["root"])),
        "different accepted transition parent",
    )
    if height == 552:
        check(len(logs) == 3, "wrong qualified parent event count")
        expected.append(([QUALIFIED, t.row(575)["root"], e["root"]], b""))
    elif height == 584:
        check(len(logs) == 4, "wrong handover event count")
        check_roster(lab, t, 1, logs)
        (late,) = t.data["rotation"]["lateVotes"]
        counts = t.data["rotation"]["lateAccounting"]
        expected.append(
            (
                [CARRIED, hx(late["slot"].to_bytes(32, "big")), hx(late["oldIndex"].to_bytes(32, "big"))],
                encode(["uint64", "uint64"], [counts["beforeOld"], counts["previousAfter"]]),
            )
        )
        receipt["late"] = counts
    else:
        check(len(logs) == 2, "wrong direct event count")
    expected.extend(
        [
            ([ENDORSED, e["root"], target["root"]], encode(["uint64", "uint64"], [support, endorsing])),
            (
                [shs.ADVANCED, e["root"], hx(height.to_bytes(32, "big"))],
                encode(["bytes32", "uint64"], [end[2], end[6]]),
            ),
        ]
    )
    own = [log for log in logs if log["address"] == lab.addresses[LINK]]
    check(
        len(own) == len(expected)
        and all(
            event["topics"] == topics and event["data"] == hx(body)
            for event, (topics, body) in zip(own, expected, strict=True)
        ),
        "wrong direct transition events",
    )
    intervals = [(576, 576)] if height == 584 else []
    intervals.append((height + 16, last))
    receipt.update(
        start=previous,
        finalized=height,
        root=e["root"],
        state=hx(end[2]),
        roster=hx(end[9]),
        history=hx(end[10]),
        rule=end[7],
        target=target["root"],
        last=last,
        support=support,
        endorsing=endorsing,
        evidenceSha256=sha256(data).hexdigest(),
        dutyCounts=duty_counts(t, *intervals),
        events=[dict(address=e["address"], topics=e["topics"], data=e["data"]) for e in logs],
    )
    return end


def direct_updates(lab, t, updates):
    contracts = bootstrap(lab, t)
    lab.stage = "linkContract"
    lab.push(OPENINGS, "constructor")
    pin = tagged(
        "6529.RotationLink.v1", ["bytes32"] * 3, [PLAN, codehash(lab, ROSTER), codehash(lab, OPENINGS)]
    )
    lab.push(LINK, "constructor", *contracts, lab.addresses[OPENINGS], pin, t.prior[0])
    application(lab, t, LINK, pin, 5)
    install(lab, t, 0, LINK)
    for previous, epoch, data in updates:
        height = epoch * 8
        check_latest(lab, t, LINK, 5, previous)
        if height <= 584:
            check(lab.call(DUTIES, "roster", prefix.FIRST + 1) == shs.ZERO, "premature activation")
        lab.stage = f"to{height}"
        seat = 1 if height == 592 else 2
        reply, logs = lab.push(LINK, "advance", data, seat=seat, preview=3 - seat)
        direct_events(lab, t, previous, epoch, data, reply, logs)
        lab.stage = f"duplicate{height}"
        shs.repeat(lab, LINK, data, "BadSequence()", reply)
        if height in t.claims:
            read_nic(lab, t, height)
    return pin


def totals(receipts):
    groups = {}
    for r in receipts:
        g = groups.setdefault(r["stage"], dict(calls=0, gas=0, bytes=0, floor=0, accepted=r["accepted"]))
        check(g["accepted"] == r["accepted"], "mixed successful and refused costs")
        g["calls"] += 1
        g["gas"] += r["gas"]
        g["bytes"] += r["size"]
        g["floor"] += r["floor"]
    return groups


def phase(result, *stages):
    rows = [r for r in result["receipts"] if r["stage"] in stages]
    check(
        {r["stage"] for r in rows} == set(stages) and all(r["accepted"] for r in rows),
        "missing or refused comparison stage",
    )
    return dict(
        gas=sum(r["gas"] for r in rows),
        bytes=sum(r["size"] for r in rows),
        calls=len(rows),
        floor=sum(r["floor"] for r in rows),
        frames=sum(r.get("dutyCounts", {}).get("frames", 0) for r in rows),
        signatures=sum(r.get("dutyCounts", {}).get("signatures", 0) for r in rows),
    )


def compare(linear_result, link_result):
    """Compare only matching checkpoints, including the cost of installing day two."""
    check(
        linear_result["mode"] == RELAY
        and link_result["mode"] == LINK
        and linear_result["sourceSha256"] == link_result["sourceSha256"],
        "different trial inputs",
    )
    pair = (linear_result, link_result)
    for stage in ("prefix", "sharedContracts"):
        rows = [[r for r in result["receipts"] if r["stage"] == stage] for result in pair]
        check(
            rows[0]
            and [(r["action"], r["calldata"], r["size"], r["gas"]) for r in rows[0]]
            == [(r["action"], r["calldata"], r["size"], r["gas"]) for r in rows[1]],
            "incomparable shared setup",
        )
    first_enrollment = [
        next(r["calldata"] for r in result["receipts"] if r["stage"] == "firstRoster") for result in pair
    ]
    check(first_enrollment[0] == first_enrollment[1], "different first enrollment")
    matches = []
    for height in (552, 584, 592):
        linear_end, direct_end = [
            next(r for r in result["receipts"] if r.get("finalized") == height) for result in pair
        ]
        check(
            all(linear_end[k] == direct_end[k] for k in ("root", "state", "history", "rule", "roster")),
            "different accepted state",
        )
        if height in (552, 584):
            first, second = [
                next(r for r in result["receipts"] if r["stage"] == f"nic{height}") for result in pair
            ]
            check(
                all(first[k] == second[k] for k in ("calldata", "root", "nic", "raters")),
                "different NIC result",
            )
        stages = [f"to{height}"]
        if height == 584:
            stages.insert(0, "secondRoster")
        matches.append(
            dict(
                height=height,
                root=linear_end["root"],
                linearLastSlot=linear_end["last"],
                directLastSlot=direct_end["last"],
                linear=phase(linear_result, *stages),
                direct=phase(link_result, f"to{height}"),
            )
        )
    return dict(
        shared=phase(linear_result, "prefix", "sharedContracts"),
        setup=dict(
            linear=phase(linear_result, "relayContract", "readerContract", "firstRoster"),
            direct=phase(link_result, "linkContract", "readerContract", "firstRoster"),
        ),
        checkpoints=matches,
        through592=dict(
            linear=phase(linear_result, "to552", "secondRoster", "to584", "to592"),
            direct=phase(link_result, "to552", "to584", "to592"),
        ),
        reads=dict(
            linear=phase(linear_result, "nic552", "nic584"), direct=phase(link_result, "nic552", "nic584")
        ),
        linearOnly=phase(linear_result, "to600"),
    )


def run(source, artifacts, *, direct=False):
    t = read(source)
    updates = packets() if direct else ()
    with chain() as rpc:
        lab = Meter(rpc, artifacts)
        if direct:
            pin = direct_updates(lab, t, updates)
        else:
            pin = REPLAY_PIN
            weights = linear(lab, t)
        result = dict(
            chainId=31337,
            hardfork="prague",
            synthetic=True,
            mode=LINK if direct else RELAY,
            bootstrap=hx(pin),
            sourceSha256=frames.HASHES,
            fixturesSha256=DIGESTS,
            addresses=lab.addresses,
            initSha256=INIT_SHA,
            gasByStage=totals(lab.receipts),
            receipts=lab.receipts,
        )
        if direct:
            result["fixturesSha256"] = {**DIGESTS, "links": LINK_SHA}
        else:
            result["weights"] = weights
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--direct", action="store_true", help="use the three ordered native links")
    mode.add_argument("--pair", action="store_true", help="run both routes on separate fresh local chains")
    cli.add_argument("--artifacts", type=Path, default=ROOT / "work/foundry-out")
    args = cli.parse_args()
    check(not args.output.exists(), "output already exists")
    result = run(args.source, args.artifacts, direct=args.direct)
    if args.pair:
        other = run(args.source, args.artifacts, direct=True)
        result = dict(comparison=compare(result, other), linear=result, direct=other)
    with args.output.open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2)
    if args.pair:
        print(result["comparison"])
    else:
        print(result["mode"], result["bootstrap"])
        for stage, bill in result["gasByStage"].items():
            print(stage, bill)
    print(sha256(args.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
