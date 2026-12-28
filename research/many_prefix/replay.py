"""Replay the native genesis-to-287 prefix under the prior weighted electorate."""

from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import blob, check, parse, u
from tools.r19 import native_relay as wire
from tools.r19.native_delivery import LATEST
from tools.r19.rotation_prefix import _ffg_bytes
from tools.r19.scale_roster import permutation
from tools.r19.shs_register import record, registration

from .pages import pages
from .source import HERE, fixed, package, profile, read as document
from .window import Window, ZERO


def _snapshot(window, height, batch, states, trace, old):
    size = len(old)
    width = size // 8
    row = trace[height - 263]
    check(row["slot"] == height and row["epoch"] == height // 8, "wrong native trace")
    rec, _, _ = record(batch, states, height)
    state = rec.value(bytes.fromhex("0c1a"), blob(row["finalityProof"], None))
    ffg, = decode([wire.FFG], window.read("finality"))
    check(_ffg_bytes(ffg) == state, "different old finality")
    participants = {}
    for item in row["participation"]:
        epoch = item["epoch"]
        key = bytes.fromhex("0c19") + u(epoch)
        check(blob(item["key"], 10) == key, "wrong participation key")
        bits = window.snapshot(epoch, old)
        if item["value"] is not None:
            value = rec.value(key, blob(item["opening"], None))
            check(value == u(width, 4) + blob(item["bitmap"], width)
                  and blob(item["value"], width + 8) == bytes.fromhex("0c190001") + value
                  and bits == int.from_bytes(value[4:], "little"), "different participation opening")
        else:
            # No absence claim from the metadata. Replay itself must show zero participation.
            check(not bits and item["bitmap"] == "0x", "unexpected missing bitmap")
        indices = [i for i in range(size) if bits >> i & 1]
        weight = sum(old[i][-1] for i in indices)
        check(weight == item["weight"], "different old weight")
        if height == 279 and epoch == 34:
            expected = parse((HERE / f"pins-{size}.json").read_bytes())
            check(len(indices) == 7 * width and weight == ffg[5] == expected["support"]
                  and ffg[3][0] < 33, "wrong support before transition")
        participants[epoch] = indices
    check(list(participants) == [height // 8 - 1, height // 8], "missing historical participation")
    return participants


def _incoming_checks(window, hand, rows, network):
    step = len(rows) // 8
    for epoch in (35, 36, 37):
        seed = blob(hand["seedMix"][str(epoch)])
        check(window.read("initialSeed", epoch) == seed, "different native mix")
        duty = permutation(network, len(rows), epoch, seed)
        for i in range(8):
            indices, = decode(["uint32[]"], window.read("committeeAt", 8 * epoch + i, seed))
            check(indices == duty[i * step:(i + 1) * step], "different native committee")
    return window.confirm(20747, rows)


def install(lab, archive, size):
    """Install a local window. Preparation is public and requires an authorized list on every call."""
    archive = Path(archive)
    pins = profile(size)
    initial, old, incoming, frames = package(archive, size)
    states, hand, trial, trace = [document(archive / (name + ".json"), size)
                                  for name in ("states", "handover", "manifest", "old-participation")]
    check(blob(hand["profileKeccak"]) == keccak(fixed(archive / "profile.json", size))
          and blob(hand["blocksKeccak"]) == keccak(fixed(archive / "blocks.bin", size))
          and blob(hand["last"]["root"]) == blob(trial["parent"]) == pins.head and len(trace) == 25
          and hand["manifestPin"] == trial["manifest_pin"] and blob(trial["config"]["pin"]) == pins.config,
          "different handover")
    registration(frames, states, hand, trial)
    checkpoint = blob(states[264]["root"])
    root = blob(trial["grant"]["roster_root"])
    check(root == frames[263][1][12] and frames[263][1][13] == 288, "different roster activation")
    fix, _, _ = record(frames, states, 264)
    roster = fix.value(bytes.fromhex("0c17") + u(20747, 4), blob(hand["authorization"]["nextRosterProof"], None))
    check(roster == fixed(archive / "roster-20747.ce", size)[4:], "different incoming list record")
    window = Window(lab, pins.anchor, initial, size)
    read = window.read
    check(read("plan") == pins.plan and read("configPin") == pins.config, "wrong deployment mode")
    window.supply(20746, old)
    old_page = next(pages(old, 20746, initial[-1][11]))
    new_page = next(pages(incoming, 20747, root))
    begin = 0
    # Always expose every native participation sample and both sides of
    # the old committee's finalization boundary, even in two-block batches.
    stride = 2 if size == 2000 else 1
    ends = (*range(stride, 263, stride), *range(263, 288))
    for i, end in enumerate(ends):
        events = window.post("relay", frames[begin:end], seat=1 + i % 2)
        check([e for e in events if e[0] == "relayed"] ==
              [("relayed", j, j, states[j]["root"]) for j in range(begin + 1, end + 1)], "different old history")
        check(read("head") == blob(states[end]["root"]) and read("mix") == blob(states[end]["randaoMix"]),
              "different prefix tip")
        if end >= 263:
            seen = _snapshot(window, end, frames, states, trace, old)
        if end < 280:
            check(read("authorized", 20747) == ZERO and not any(e[0] == "authorized" for e in events),
                  "early authorization")
        if end == 264:
            check(read("announced", 20747) == root, "wrong announcement")
        if end == 279:
            window.refuse("UnknownRoster()", "openRoster", 20747, *new_page)
        if end == 280:
            check(("final", 33, states[264]["root"], 264) in events
                  and ("authorized", 20747, trial["grant"]["roster_root"], states[264]["root"]) in events,
                  "missing old authorization")
        if end >= 280:
            check(read("authorized", 20747) == root and decode(LATEST, read("latest"))
                  == (checkpoint, 33, 264, 264, 1, frames[263][1][3]), "wrong finalized checkpoint")
        begin = end
    check({str(k): v for k, v in seen.items()} == hand["participation"], "different retained sets")
    window.refuse("BadProof()", "openRoster", 20747, *old_page)
    window.refuse("BadProof()", "openRoster", 20747, 0, old_page[1], new_page[2])
    window.supply(20747, incoming)
    window.confirm(20746, old)
    weights = _incoming_checks(window, hand, incoming, initial[-1][0])
    check(read("head") == pins.head, "wrong prefix result")
    return dict(plan=pins.plan, head=pins.head, anchor=pins.anchor, roster=root, weights=weights)
