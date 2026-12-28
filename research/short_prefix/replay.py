"""From a trusted Trial 05 genesis, certify E264 using the signed epoch ending at 287."""

from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import blob, check, parse, u
from research.thousand_prefix.pages import pages
from research.thousand_prefix.replay import _incoming_checks, _snapshot
from research.thousand_prefix.source import ANCHOR, CONFIG, HEAD, PLAN, fixed, package
from research.thousand_prefix.window import Window, ZERO
from tools.r19.compact import hx
from tools.r19.native_delivery import LATEST
from tools.r19.shs_paths import build as history
from tools.r19.shs_register import record, registration

from research.many_prefix.window import Window as LargeWindow

from .build import bytecodes, verify_build
from .wide import batch


class Direct:
    def __init__(self, lab, initial, seats, anchor, plan, config):
        self.size = seats
        check(not lab.addresses and not lab.artifacts and not lab.receipts and lab.rpc("eth_chainId") == hex(31337)
              and lab.rpc("eth_blockNumber") == "0x0", "expected a fresh local lab")
        verify_build(lab.out, seats)
        self.lab = lab
        events = self.post("constructor", anchor, initial, ZERO, seat=0)
        check(events == [("authorized", 20746, hx(initial[-1][11]), hx(initial[2]))]
              and self.read("bootstrap") == anchor and self.read("grantPin") == ZERO
              and self.read("plan") == plan and self.read("configPin") == config, "wrong constructor")
        for i, (name, getter) in enumerate((("SeatBook", "book"), ("ShortProofs", "proofs")), 1):
            create = bytecodes(lab.out, name)[0]
            method = "start" + getter.capitalize()
            self.refuse("WrongBootstrap()", method, create[:-1])
            self.post(method, create, seat=i)
            self.refuse("WrongBootstrap()", method, create)
            self._bind(name, getter)


class ShortWindow(Direct, Window):
    pass


class BroadWindow(Direct, LargeWindow):
    pass


def arguments(frames, states, trace, openings, seats):
    step = batch(seats)
    p = trace[16]
    check(p["slot"] == 279 and trace[17]["slot"] == 280 and trace[-1]["slot"] == 287, "wrong trace")
    points = [(frames[h - 1][1], blob(states[h]["fieldsHash"])) for h in (264, 279)]
    paths = history(frames, [])
    first = [blob(p["finalityProof"], None), *(blob(row["opening"], None) for row in p["participation"])]
    for key, expected, proof in zip(
            (bytes.fromhex("0c11") + u(e) for e in (32, 33, 34)),
            (states[h]["randaoMix"] for h in (263, 271, 279)), openings[:3], strict=True):
        rec, _, _ = record(frames, states, 279)
        check(rec.value(key, proof) == blob(expected), "wrong parent seed")
    for epoch, proof in zip((33, 34), openings[3:], strict=True):
        rec, _, _ = record(frames, states, 279)
        key = bytes.fromhex("0c18") + u(epoch)
        check(rec.value(key, proof) == blob(states[8 * epoch]["root"]), "wrong parent target")
    first.extend(openings)
    first.extend((paths.path(0, 264), paths.path(264, 279), paths.path(272, 279)))
    last = [blob(trace[-1]["finalityProof"], None),
            *(blob(row["opening"], None) for row in trace[-1]["participation"])]
    pieces = [frames[i:i + step] for i in range(279, 287, step)]
    return (points, first, pieces[0], blob(trace[17]["finalityProof"], None)), pieces[1:-1], (pieces[-1], last)


def _stage(window, first, middle, last, genesis, new_page):
    points, paths, frames, realized = first
    wrong = list(paths)
    wrong[0] = realized
    window.refuse("WrongBlock()", "prepare", points, wrong, frames, realized)
    for i, j in ((1, 2), (3, 4), (6, 7)):
        wrong = list(paths)
        wrong[i] = paths[j]
        window.refuse("WrongKey()", "prepare", points, wrong, frames, realized)
    for i in range(8, 11):
        wrong = list(paths)
        wrong[i] = bytes.fromhex("0100")
        window.refuse("WrongAncestor()", "prepare", points, wrong, frames, realized)
    check(not window.post("prepare", *first, seat=1), "early event")
    # Anyone can recover the exact first result from the public prepare input.
    payload, = decode(["bytes"], window.read("prepare", *first))
    check(window.read("head") == genesis and window.read("slot") == ZERO and window.read("authorized", 20747) == ZERO,
          "intermediate result became authority")
    window.refuse("NoFinality()", "latest")
    window.refuse("UnknownRoster()", "openRoster", 20747, *new_page)
    window.refuse("WrongBranch()", "complete", payload[:-1] + bytes([payload[-1] ^ 1]), *last)
    for i, piece in enumerate(middle):
        window.refuse("WrongBranch()", "complete", payload, *last)
        previous = payload
        check(not window.post("resume", previous, piece, seat=2 - i % 2), "early resume event")
        payload, = decode(["bytes"], window.read("resume", previous, piece))
        check(window.read("head") == genesis and window.read("authorized", 20747) == ZERO, "published on resume")
    bad = (*last[0][:-1], frames[0])
    window.refuse("WrongBranch()", "complete", payload, bad, last[1])
    check(window.read("head") == genesis and window.read("authorized", 20747) == ZERO, "bad retry")
    result = window.post("complete", payload, *last, seat=2)
    window.refuse("WrongBranch()", "complete", payload, *last)
    return result


def _install(lab, archive, openings, seats=1000):
    archive = Path(archive)
    if seats == 1000:
        initial, old, incoming, frames = package(archive)
        anchor, plan, config, head = ANCHOR, PLAN, CONFIG, HEAD
        make, part, snap, duties, raw = ShortWindow, pages, _snapshot, _incoming_checks, fixed

        def read(path):
            return parse(raw(path))
    else:
        from research.many_prefix import source, replay
        pins = source.profile(seats)
        anchor, plan, config, head = pins.anchor, pins.plan, pins.config, pins.head
        initial, old, incoming, frames = source.package(archive, seats)
        make, part, snap, duties = BroadWindow, replay.pages, replay._snapshot, replay._incoming_checks

        def read(path):
            return source.read(path, seats)

        def raw(path):
            return source.fixed(path, seats)
    states, hand, trial, trace = [read(archive / (name + ".json"))
                                  for name in ("states", "handover", "manifest", "old-participation")]
    check(blob(hand["profileKeccak"]) == keccak(raw(archive / "profile.json"))
          and blob(hand["blocksKeccak"]) == keccak(raw(archive / "blocks.bin"))
          and blob(hand["last"]["root"]) == blob(trial["parent"]) == head and len(trace) == 25
          and hand["manifestPin"] == trial["manifest_pin"] and blob(trial["config"]["pin"]) == config,
          "different handover")
    registration(frames, states, hand, trial)
    checkpoint = blob(states[264]["root"])
    root = blob(trial["grant"]["roster_root"])
    check(root == frames[263][1][12] and frames[263][1][13] == 288, "different roster activation")
    fix, _, _ = record(frames, states, 264)
    roster = fix.value(bytes.fromhex("0c17") + u(20747, 4), blob(hand["authorization"]["nextRosterProof"], None))
    check(roster == raw(archive / "roster-20747.ce")[4:], "different incoming list record")
    first, middle, last = arguments(frames, states, trace, openings, seats)
    win = make(lab, initial, seats, anchor, plan, config)
    win.supply(20746, old)
    old_page = next(part(old, 20746, initial[-1][11]))
    new_page = next(part(incoming, 20747, root))
    events = _stage(win, first, middle, last, initial[2], new_page)
    check(events == [("final", 33, hx(checkpoint), 264), ("authorized", 20747, hx(root), hx(checkpoint)),
                     ("relayed", 287, 287, hx(head))], "wrong publication")
    check(win.read("authorized", 20747) == root and decode(LATEST, win.read("latest"))
          == (checkpoint, 33, 264, 264, 1, frames[263][1][3]), "wrong finalized checkpoint")
    check(win.read("head") == head and win.read("mix") == blob(states[-1]["randaoMix"]), "wrong signed tip")
    seen = snap(win, 287, frames, states, trace, old)
    check({str(k): v for k, v in seen.items()} == hand["participation"], "different retained sets")
    win.refuse("BadProof()", "openRoster", 20747, *old_page)
    win.refuse("BadProof()", "openRoster", 20747, 0, old_page[1], new_page[2])
    win.supply(20747, incoming)
    win.confirm(20746, old)
    weights = duties(win, hand, incoming, initial[-1][0])
    return dict(plan=plan, head=head, anchor=anchor, roster=root, weights=weights)
