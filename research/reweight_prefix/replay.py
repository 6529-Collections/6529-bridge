"""The old signed short link followed by root-checked successor weights."""

from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h, hx
from reader.codec import blob, check, parse, u
from research.many_prefix.window import Window as Large
from research.short_prefix import companion_paths
from research.short_prefix.replay import _stage, arguments
from research.thousand_prefix.build import bytecodes
from research.thousand_prefix.window import Window as Small, ZERO
from tools.r19.native_delivery import LATEST
from tools.r19.scale_roster import permutation
from tools.r19.shs_register import record, registration

from .build import verify_build
from .pages import old_controls, update, weight_pages


class Start:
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


class Window(Start, Small):
    pass


class LargerWindow(Start, Large):
    pass


def _getters(window, network, epoch, day, rows):
    # Explicitly compare both day selectors after the incoming list closes.
    seed = window.read("initialSeed", epoch)
    order = permutation(network, len(rows), epoch, seed)
    width = len(rows) // 8
    total = sum(row[-1] for row in rows)
    for j in range(8):
        at = 8 * epoch + j
        answer = window.lab.call("SeatBook", "duty", day, network, at, seed)
        indices, keys, weights = decode(["uint32[]", "bytes", "uint64[]"], answer)
        check(indices == order[j * width:(j + 1) * width] and weights == tuple(rows[i][-1] for i in indices),
              "different native duties or weights")
        expected = b"".join(bytes(16) + rows[i][5][:48] + bytes(16) + rows[i][5][48:] for i in indices)
        check(keys == expected, "different padded points")
        answer = window.lab.call("SeatBook", "primary", day, network, at, seed)
        index, kid, point = decode(["uint32", "bytes32", "bytes"], answer)
        left = sum(r[-1] for r in rows[:index])
        draw = int.from_bytes(h("ChainProposer.v1", network, at, seed), "big") % total
        check(left <= draw < left + rows[index][-1] and kid == rows[index][3]
              and point == bytes(16) + rows[index][5][:48] + bytes(16) + rows[index][5][48:], "different primary")
        if day == 20747:
            check(window.read("proposerAt", at, seed, index) == kid, "different proposer read")
    for i in (0, 1, 127, 128, len(rows) - 1):
        check(int.from_bytes(window.read("activeWeight", day, i), "big") == rows[i][-1], "wrong weight by position")
        check(int.from_bytes(window.lab.call("SeatBook", "position", day, rows[i][3]), "big") == i, "wrong position")


def install(lab, archive, companion, seats=1000):
    archive = Path(archive)
    openings = companion_paths(archive, companion, seats)
    if seats == 1000:
        from research.thousand_prefix import replay, source
        initial, old, incoming, frames = source.package(archive)
        anchor, plan, config, head = source.ANCHOR, source.PLAN, source.CONFIG, source.HEAD
        make = Window
        fixed = source.fixed
    else:
        from research.many_prefix import replay, source
        pins = source.profile(seats)
        anchor, plan, config, head = pins.anchor, pins.plan, pins.config, pins.head
        initial, old, incoming, frames = source.package(archive, seats)
        make = LargerWindow

        def fixed(path):
            return source.fixed(path, seats)
    states, hand, trial, trace = [parse(fixed(archive / (name + ".json")))
                                  for name in ("states", "handover", "manifest", "old-participation")]
    check(blob(hand["profileKeccak"]) == keccak(fixed(archive / "profile.json"))
          and blob(hand["blocksKeccak"]) == keccak(fixed(archive / "blocks.bin"))
          and blob(hand["last"]["root"]) == blob(trial["parent"]) == head and len(trace) == 25
          and hand["manifestPin"] == trial["manifest_pin"] and blob(trial["config"]["pin"]) == config,
          "different handover")
    registration(frames, states, hand, trial)
    checkpoint = blob(states[264]["root"])
    root = blob(trial["grant"]["roster_root"])
    check(root == frames[263][1][12] and frames[263][1][13] == 288, "different roster activation")
    fix, _, _ = record(frames, states, 264)
    roster = fix.value(bytes.fromhex("0c17") + u(20747, 4), blob(hand["authorization"]["nextRosterProof"], None))
    check(roster == fixed(archive / "roster-20747.ce")[4:], "different incoming list record")
    first, middle, last = arguments(frames, states, trace, openings, seats)
    new_page = next(weight_pages(old, incoming, root))
    win = make(lab, initial, seats, anchor, plan, config)
    old_controls(win, old, initial[-1][11])
    win.supply(20746, old)
    events = _stage(win, first, middle, last, initial[2], new_page)
    check(events == [("final", 33, hx(checkpoint), 264), ("authorized", 20747, hx(root), hx(checkpoint)),
                     ("relayed", 287, 287, hx(head))], "wrong publication")
    check(win.read("authorized", 20747) == root and decode(LATEST, win.read("latest"))
          == (checkpoint, 33, 264, 264, 1, frames[263][1][3]), "wrong finalized checkpoint")
    check(win.read("head") == head and win.read("mix") == blob(states[-1]["randaoMix"]), "wrong signed tip")
    seen = replay._snapshot(win, 287, frames, states, trace, old)
    check({str(k): v for k, v in seen.items()} == hand["participation"], "different retained sets")
    update(win, old, incoming, root)
    win.confirm(20746, old)
    weights = replay._incoming_checks(win, hand, incoming, initial[-1][0])
    _getters(win, initial[-1][0], 35, 20746, old)
    _getters(win, initial[-1][0], 36, 20747, incoming)
    return dict(plan=plan, head=head, anchor=anchor, roster=root, weights=weights)
