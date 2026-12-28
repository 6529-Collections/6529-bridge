"""Install the authenticated old prefix on a fresh local Prague lab."""

from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import blob, check, parse, u
from tools.r19 import native_relay as wire
from tools.r19.native_delivery import LATEST, receipt_events
from tools.r19.rotation_prefix import _ffg_bytes
from tools.r19.shs_register import record, registration

from .build import verify_build
from .source import ANCHOR, CONFIG, HEAD, PLAN, fixed, package

NAME = "BlsWindow"
ZERO = bytes(32)


def _check_seen(read, old, item):
    epoch = item["epoch"]
    bits = sum(int(decode(["bool"], read("seen", epoch, r[3]))[0]) << i for i, r in enumerate(old))
    weight = sum(r[-1] for i, r in enumerate(old) if bits >> i & 1)
    # Wire positions 0..7 are the low to high bits of the first byte.
    packed = bits.to_bytes(8, "little") if bits else b""
    check("0x" + packed.hex() == item["bitmap"] and weight == item["weight"], "different old participation")
    return [i for i in range(64) if bits >> i & 1]


def _snapshot(read, height, batch, states, trace, old):
    row = trace[height - 263]
    check(row["slot"] == height and row["epoch"] == height // 8, "wrong native trace")
    rec, _, _ = record(batch, states, height)
    state = rec.value(bytes.fromhex("0c1a"), blob(row["finalityProof"], None))
    ffg, = decode([wire.FFG], read("finality"))
    check(_ffg_bytes(ffg) == state, "different old finality")
    participants = {}
    for item in row["participation"]:
        epoch = item["epoch"]
        key = bytes.fromhex("0c19") + u(epoch)
        check(blob(item["key"], 10) == key, "wrong participation key")
        if item["value"] is not None:
            value = rec.value(key, blob(item["opening"], None))
            check(value == u(8, 4) + blob(item["bitmap"], 8)
                  and blob(item["value"], 16) == bytes.fromhex("0c190001") + value, "different opening")
        else:
            # Do not infer nonmembership. Compare the empty participation directly with replay.
            check(item["bitmap"] == "0x" and item["weight"] == 0, "unexpected missing bitmap")
        participants[epoch] = _check_seen(read, old, item)
    check(list(participants) == [height // 8 - 1, height // 8], "missing old participation")
    if height == 279:
        check(row["participation"][-1]["bitmap"] == "0xefbbbfddffffff7b"
              and ffg[5] == 1842500 and ffg[3][0] < 33, "wrong pre-transition support")
    return participants


def install(lab, archive):
    """Use only the fresh Lab's first deployment. Leave its verified BlsWindow in place."""
    archive = Path(archive)
    check(not lab.addresses and not lab.artifacts and not lab.receipts and lab.rpc("eth_chainId") == hex(31337)
          and lab.rpc("eth_blockNumber") == "0x0", "expected a fresh local lab")
    verify_build(lab.out)
    initial, old, incoming, frames = package(archive)
    states, hand, trial, trace = [parse(fixed(archive / (name + ".json")))
                                  for name in ("states", "handover", "manifest", "old-participation")]
    check(blob(hand["profileKeccak"]) == keccak(fixed(archive / "profile.json"))
          and blob(hand["blocksKeccak"]) == keccak(fixed(archive / "blocks.bin"))
          and blob(hand["last"]["root"]) == blob(trial["parent"]) == HEAD and len(trace) == 25
          and hand["manifestPin"] == trial["manifest_pin"] and blob(trial["config"]["pin"]) == CONFIG,
          "different handover")
    registration(frames, states, hand, trial)
    checkpoint = blob(states[264]["root"])
    root = blob(trial["grant"]["roster_root"])
    check(root == frames[263][1][12] and frames[263][1][13] == 288, "different roster activation")
    fix, _, _ = record(frames, states, 264)
    roster = fix.value(bytes.fromhex("0c17") + u(20747, 4), blob(hand["authorization"]["nextRosterProof"], None))
    check(roster == fixed(archive / "roster-20747.ce")[4:], "different incoming list record")

    def read(method, *args):
        return lab.call(NAME, method, *args)

    def post(method, *args, seat=0):
        lab.push(NAME, method, *args, seat=seat)
        bill = lab.receipts[-1]
        bill["events"] = receipt_events(lab.rpc("eth_getTransactionReceipt", bill["tx"]))
        return bill["events"]

    def supply(day, expected, rows, seat):
        total = sum(r[-1] for r in rows)
        events = post("openRoster", day, rows, seat=seat)
        check(events == [("opened", day, "0x" + expected.hex(), total, total, 0)]
              and decode(["bytes32", "uint256", "uint64", "uint64", "uint64"], read("roster", day))
              == (expected, 64, total, total, 0), "different opened list")

    post("constructor", ANCHOR, initial, ZERO)
    check(read("bootstrap") == ANCHOR and read("grantPin") == ZERO and read("plan") == PLAN
          and read("configPin") == CONFIG, "wrong deployment mode")
    supply(20746, initial[-1][11], old, 1)
    begin = 0
    for i, end in enumerate((*range(12, 253, 12), 263, 264, 272, 279, 280, 287)):
        events = post("relay", frames[begin:end], seat=1 + i % 2)
        check([e for e in events if e[0] == "relayed"] ==
              [("relayed", j, j, states[j]["root"]) for j in range(begin + 1, end + 1)], "different old history")
        check(read("head") == blob(states[end]["root"]) and read("mix") == blob(states[end]["randaoMix"]),
              "different prefix tip")
        if end >= 263:
            seen = _snapshot(read, end, frames, states, trace, old)
        if end < 280:
            check(read("authorized", 20747) == ZERO and not any(e[0] == "authorized" for e in events),
                  "early authorization")
        if end == 264:
            check(read("announced", 20747) == root, "wrong announcement")
        if end == 280:
            check(("final", 33, states[264]["root"], 264) in events
                  and ("authorized", 20747, trial["grant"]["roster_root"], states[264]["root"]) in events,
                  "missing old authorization")
        if end >= 280:
            check(read("authorized", 20747) == root and decode(LATEST, read("latest"))
                  == (checkpoint, 33, 264, 264, 1, frames[263][1][3]), "wrong finalized checkpoint")
        begin = end
    check({str(k): v for k, v in seen.items()} == hand["participation"], "different retained sets")
    supply(20747, root, incoming, 2)
    for epoch in (35, 36, 37):
        check(read("initialSeed", epoch) == blob(hand["seedMix"][str(epoch)]), "different seed")
    for day, rows in ((20746, old), (20747, incoming)):
        check(decode(["bytes32[]"], read("ids", day))[0] == tuple(r[3] for r in rows), "wrong seat order")
    weights = [int.from_bytes(read("activeWeight", 20747, i), "big") for i in range(64)]
    check(weights == [e[-1] for e in incoming] and read("head") == HEAD, "wrong prefix result")
    return dict(plan=PLAN, head=HEAD, anchor=ANCHOR, roster=root, weights=weights)
