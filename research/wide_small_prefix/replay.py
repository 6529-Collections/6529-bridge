"""The old signed short link followed by root-checked successor weights."""

from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h, hx
from reader.codec import blob, check, parse, u
from research.short_prefix import companion_paths
from research.short_prefix.replay import _stage, arguments
from research.thousand_prefix.build import bytecodes
from research.many_prefix.window import Window as Large, ZERO
from tools.r19.native_delivery import LATEST, FINAL, TRANSFER, RELAYED, OPENED
from tools.r19.scale_roster import permutation
from tools.r19.shs_register import record, registration

from .build import HELPERS, verify_build, artifact
from .pages import tree, pages
from tools.r19.sepolia import raw, calldata
from research.reweight_prefix.replay import _getters
from .pages import old_controls, update, weight_pages


def receipt_events(receipt, window):
    """Retain enough of each public EVM receipt to match every native event in order."""
    result = []
    for i, log in enumerate(receipt["logs"]):
        check(log["address"].lower() == window and log["transactionHash"] == receipt["transactionHash"]
              and log["blockHash"] == receipt["blockHash"] and int(log["logIndex"], 16) == i
              and not log.get("removed"), "different local event")
        topic, *values = log["topics"]
        data = log["data"]
        if topic == FINAL:
            event = ("final", int(values[0], 16), values[1], int(data, 16))
        elif topic == TRANSFER:
            event = ("authorized", int(values[0], 16), values[1], data)
        elif topic == RELAYED:
            event = ("relayed", int(values[0], 16), int(values[1], 16), values[2])
        elif topic == OPENED:
            event = ("opened", int(values[0], 16), values[1], *decode(["uint64"] * 3, raw(data)))
        else:
            raise ValueError("unknown relay event")
        result.append(event)
    return result


class Window(Large):
    def post(self, method, *args, seat):
        name = "BlsWindow"
        self.lab.push(name, method, *args, seat=seat)
        bill = self.lab.receipts[-1]
        check(bill["gas"] <= 16_000_000 and bill["size"] <= 125_000, "outside local transaction limits")
        receipt = self.lab.rpc("eth_getTransactionReceipt", bill["tx"])
        bill["events"] = receipt_events(receipt, self.lab.addresses[name])
        if self.size == 4096 and method == "complete":
            check(not bill["events"] and self.read("slot") == ZERO and self.read("authorized", 20747) == ZERO,
                  "early authority on terminal proof")
            self.refuse("NoFinality()", "latest")
            # Recreate the checked result from the terminal proof supplied by a different caller.
            result, = decode(["bytes"], self.read(method, *args))
            self.refuse("WrongBranch()", "publish", args[0])
            self.refuse("WrongBranch()", "publish", result[:-1] + bytes([result[-1] ^ 1]))
            events = self.post("publish", result, seat=1)
            self.refuse("WrongBranch()", "publish", result)
            return events
        return bill["events"]

    def __init__(self, lab, initial, seats, anchor, plan, config):
        self.size = seats
        check(not lab.addresses and not lab.artifacts and not lab.receipts and lab.rpc("eth_chainId") == hex(31337)
              and lab.rpc("eth_blockNumber") == "0x0", "expected a fresh local lab")
        verify_build(lab.out, seats)
        self.lab = lab
        for name in HELPERS:
            lab.push(name, "constructor")
            check(raw(lab.rpc("eth_getCode", lab.addresses[name], "latest")) == bytecodes(lab.out, name)[1],
                  "changed helper " + name)
        helpers = [lab.addresses[k] for k in HELPERS]
        window = artifact(lab.out, "BlsWindow")
        for i in range(len(helpers)):
            other = helpers.copy()
            other[i] = helpers[(i + 1) % len(helpers)]
            data = calldata(window, "constructor", anchor, initial, ZERO, other)
            tx = {"data": data, "gas": hex(16_000_000), "from": lab.users[0]}
            lab.rpc("eth_call", tx, "latest", expected_error=hx(keccak(b"WrongBootstrap()")[:4]))
        events = self.post("constructor", anchor, initial, ZERO, helpers, seat=0)
        check(events == [("authorized", 20746, hx(initial[-1][11]), hx(initial[2]))]
              and self.read("bootstrap") == anchor and self.read("grantPin") == ZERO
              and self.read("plan") == plan and self.read("configPin") == config, "wrong constructor")
        creation = bytecodes(lab.out, "SeatBook")[0]
        self.refuse("WrongBootstrap()", "startBook", creation[:-1])
        self.post("startBook", creation, seat=1)
        self.refuse("WrongBootstrap()", "startBook", creation)
        self._bind("SeatBook", "book")

    def supply(self, day, rows):
        if self.size == 4096:
            self.refuse('WrongBranch()', 'publish', b'')
        root = self.read("authorized", day)
        expected, totals, _, _ = tree(rows, day)
        check(root == expected, "list not authorized")
        for j, (offset, page, proof) in enumerate(pages(rows, day, root)):
            if not j:
                self.refuse("BadProof()", "openRoster", day, offset, page, proof[:-1] + bytes([proof[-1] ^ 1]))
            events = self.post("openRoster", day, offset, page, proof, seat=1 + j % 2)
            if not j:
                self.refuse("BadPage()", "openRoster", day, offset, page, proof)
            current = decode(["bytes32", "uint256", "uint64", "uint64", "uint64"], self.read("roster", day))
            next_pos = min(offset + 32, self.size)
            actual = int.from_bytes(self.lab.call("SeatBook", "progress", day), "big")
            check(actual == next_pos, "incomplete append")
            if next_pos < self.size:
                check(not events and current == (ZERO, 0, 0, 0, 0), "premature roster")
            else:
                check(events == [("opened", day, hx(root), *totals)] and current == (root, self.size, *totals),
                      "wrong enrollment totals")


def install(lab, archive, companion, seats):
    archive = Path(archive)
    openings = companion_paths(archive, companion, seats)
    from research.many_prefix import replay, source
    pins = source.profile(seats)
    initial, old, incoming, frames = source.package(archive, seats)
    anchor, plan, config, head = pins.anchor, pins.plan, pins.config, pins.head
    make = Window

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
