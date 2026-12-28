"""Check the signed SHS projection and its raw NIC proof on a fresh local EVM.

No configurable RPC, real assets, external signers or operator list. Receipt
measurements include calldata. This linear branch is a differential reference.
Trial 01 uses an independent enrollment pin. Trial 02 requires the registration
record under the finalized old roster before accepting any SHS block.
"""

import argparse
import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import perf_counter, sleep

import rlp
from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import blob, check, parse

from .annual_cost_local import artifact
from .certified_standing import DEPLOYER
from .compact_cost import tx_record
from .daily_cost import chain, hx
from .native_delivery import LATEST
from .native_relay import FFG
from .native_relay import STATE as NATIVE_STATE
from .native_relay import pin as start_pin
from .sepolia import ROOT, calldata, raw
from .shs_fixture import (
    MANIFEST,
    OPENINGS,
    REGISTERED_HEAD,
    REGISTERED_MANIFEST,
    tagged,
)
from .shs_frames import BUNDLE, FRAME, NIC
from .shs_frontier import (
    PREFIX,
    PREFIX_SHA,
    REGISTERED_ANCHOR,
    REGISTERED_PREFIX_SHA,
    REGISTERED_SUFFIX_SHA,
    SUFFIX_SHA,
)
from .shs_prefix import ANCHOR, HEAD, LAYOUT

GRANT = blob("0x1d3135ac3109b27d2a9becf2748c6c3fc386078da89912a62090dc9e98f2312b")
STATE = "(bytes32,bytes32,bytes32,uint64,uint64,uint64,uint64,uint32,bytes32,bytes32,bytes32,uint32)"
OBSERVED = hx(keccak(b"Observed(uint64,bytes32,bytes32,bytes32)"))
VOTED = hx(keccak(b"FirstVote(uint64,uint32,uint64,bytes32)"))
REALIZED = hx(keccak(b"Realized(uint64,uint64,bytes32)"))
ADVANCED = hx(keccak(b"Advanced(bytes32,uint64,bytes32,uint64)"))
ZERO = bytes(32)


@dataclass(frozen=True)
class Trial:
    name: str
    anchor: bytes
    head: bytes
    manifest: bytes
    prefix: Path
    prefix_sha: str
    source_sha: str
    day_sha: str
    bundle_sha: str
    absent: int
    support: int
    total: int
    registration_sha: str | None = None

    @property
    def registered(self):
        return self.registration_sha is not None


ORIGINAL = Trial(
    "01", ANCHOR, HEAD, MANIFEST, PREFIX, PREFIX_SHA, SUFFIX_SHA,
    "b79dc735292f9de642279df17b40f6c09da9f0c40028232ad908d918f91d8ab8",
    "bc0ad9dabad3245bfc006f857675b1043c48089df955cc426dbc565104bc019c",
    3, 96749, 113464,
)
REGISTERED = Trial(
    "02", REGISTERED_ANCHOR, REGISTERED_HEAD, REGISTERED_MANIFEST,
    PREFIX.with_name("prefix-02.abi"), REGISTERED_PREFIX_SHA, REGISTERED_SUFFIX_SHA,
    "8120deec8cde5a301b6c8a79ebd1bd46efdf03c6dd445cde50d6fc26c6dc982c",
    "c0579ca504900bbf84c3f9c76c0e182c05aab1aa279e53b55101db731d2bcf8d",
    5, 89000, 106500,
    "69c66634d5c4773440390d0354ec28291ff414e0010b9c31d4dff289269be9da",
)
TRIALS = {t.name: t for t in (ORIGINAL, REGISTERED)}


def fixed(path, expected):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == expected, "different frozen input " + path.name)
    return data


def source(path, trial):
    """Bind the requested trial and its native absence to the exact offline export."""
    suffix = parse(fixed(path, trial.source_sha))
    rows = suffix["blocks"]
    check(suffix["synthetic"] is True and blob(suffix["manifest_pin"]) == trial.manifest
          and blob(rows[0]["parent"]) == trial.head and [r["slot"] for r in rows] == list(range(288,329)),
          "different SHS window")
    check((suffix["W"],suffix["X"],suffix["F"]) == (trial.total,trial.total,0)
          and suffix["absent"] == dict(epoch=38, index=trial.absent, slot=311, still_justified=True),
          "wrong trial participation")
    included = [v["index"] for row in rows for v in row["votes"] if v["slot"] // 8 == 38]
    check(sorted(included) == [i for i in range(6) if i != trial.absent] and not rows[24]["votes"]
          and rows[24]["before"]["current_weight"] == rows[24]["after"]["previous_weight"] == trial.support,
          "wrong included voters")
    return suffix


class Lab:
    """Use the development chain's funded accounts, exclusively for zero-value calls."""

    def __init__(self, rpc, out):
        check(rpc("eth_chainId") == hex(31337) and rpc("eth_blockNumber") == "0x0", "expected new local chain")
        self.rpc, self.out, self.receipts = rpc, out, []
        self.users = rpc("eth_accounts")[:3]
        self.addresses, self.artifacts = {}, {}

    def call(self, name, method, *args):
        data = calldata(self.artifacts[name], method, *args)
        return raw(self.rpc("eth_call", dict(to=self.addresses[name], data=data), "latest"))

    def push(self, name, method, *args, seat=0, preview=None, refused=None):
        create = method == "constructor"
        check(seat in (0, 1, 2) and self.rpc("eth_chainId") == hex(31337), "wrong sender or chain")
        if create:
            check(seat == 0 and name not in self.artifacts, "different deployer or duplicate creation")
            self.artifacts[name] = artifact(self.out, name, name)
            nonce = int(self.rpc("eth_getTransactionCount", self.users[seat], "latest"), 16)
            self.addresses[name] = hx(keccak(rlp.encode([DEPLOYER, nonce]))[-20:])
        data = calldata(self.artifacts[name], method, *args)
        check(len(raw(data)) <= (49152 if create else 130000), "oversize " + name)
        tx = {"from": self.users[seat], "data": data, "gas": hex(16_000_000)}
        if not create:
            tx["to"] = self.addresses[name]
        before = perf_counter()
        if refused:
            self.rpc("eth_call", tx, "latest", expected_error=hx(keccak(refused.encode())[:4]))
            answer = b""
        else:
            answer = raw(self.rpc("eth_call", tx, "latest"))
        if preview is not None:
            check(preview != seat and preview in (1, 2), "expected a different submitter")
            simulation = {**tx, "from": self.users[preview]}
            check(raw(self.rpc("eth_call", simulation, "latest")) == answer, "relay-dependent result")
        sent = perf_counter()
        txid = self.rpc("eth_sendTransaction", tx)
        for _ in range(100):
            r = self.rpc("eth_getTransactionReceipt", txid)
            if r:
                break
            sleep(0.02)
        observed = perf_counter()
        check(r and r["transactionHash"] == txid and r["from"] == tx["from"] and r["to"] == tx.get("to")
              and r["status"] == hex(int(not refused)) and
              r["contractAddress"] == (self.addresses[name] if create else None), "different receipt")
        block = self.rpc("eth_getBlockByNumber", r["blockNumber"], False)
        check(r["blockHash"] == block["hash"] and block["transactions"] == [txid], "different destination")
        if create:
            check(raw(self.rpc("eth_getCode", self.addresses[name], "latest")) == answer and 0 < len(answer) <= 24576,
                  "unexpected runtime")
        if refused:
            check(not r["logs"], "unexpected event on refusal")
        record = tx_record(r, name + "." + method, data)
        record.update(accepted=not refused, seat=seat, preview=preview, refused=refused,
                      simulationMs=round((sent-before)*1000,3), inclusionMs=round((observed-sent)*1000,3))
        self.receipts.append(record)
        return answer, r["logs"]


def point(row):
    return (row["epoch"], blob(row["root"]))


def check_snapshot(observed, fields, root, profile):
    """Compare every published field to the trial's gapless native checkpoint."""
    digest = keccak(encode(["bytes32", NATIVE_STATE], [keccak(b"6529.State.v2"), fields]))
    network, rule, height, time_ms, epoch = fields[:5]
    expected = (network, root, digest, epoch, height, height, time_ms, rule,
                fields[16], fields[11], fields[15], profile)
    check(observed == expected, "different native checkpoint metadata")


def finality(row):
    f = row["after"]
    return (f["bits"], point(f["previous_justified"]), point(f["justified"]), point(f["finalized"]),
            f["previous_weight"], f["current_weight"], f["oldest_epoch"])


def checked_events(lab, logs, rows, weights, end):
    expected = []
    for b in rows:
        if b["before"]["finalized"] != b["after"]["finalized"]:
            epoch, root = point(b["after"]["finalized"])
            expected.append((REALIZED, b["slot"], epoch, root))
        for vote in b["votes"]:
            i = vote["index"]
            expected.append((VOTED, vote["slot"], i, weights[i], blob(vote["target"]["root"])))
        expected.append((OBSERVED, b["slot"], blob(b["root"]), blob(b["mix"]), blob(b["history"])))
    expected.append((ADVANCED, end[1], end[5], end[2], end[6]))
    check(len(expected) == len(logs), "different event count")
    for i, (log, event) in enumerate(zip(logs, expected, strict=True)):
        kind, *words = event
        check(log["address"] == lab.addresses["ShsRelay"] and not log["removed"] and int(log["logIndex"],16)==i
              and log["transactionHash"] == lab.receipts[-1]["tx"] and log["blockHash"] == lab.receipts[-1]["block"]
              and log["topics"][0] == kind and len(log["topics"]) == 3, "different log header")
        data = b"".join(raw(t) for t in log["topics"][1:]) + raw(log["data"])
        check(data == b"".join(w.to_bytes(32, "big") if type(w) is int else w for w in words), "different log data")
    lab.receipts[-1]["events"] = [{"topics": r["topics"], "data":r["data"]} for r in logs]


def install(lab, *, direct=False, trial=ORIGINAL):
    pin, batch, claim, weights, _ = _install(lab, direct, trial)
    return pin, batch, claim, weights


def _install(lab, direct, trial):
    initial, old, incoming, frames = decode(LAYOUT, fixed(trial.prefix, trial.prefix_sha))
    config, day, heads = decode(OPENINGS, fixed(PREFIX.with_name(f"trial-{trial.name}.abi"), trial.day_sha))
    prior, peaks, batch, claim = decode(BUNDLE, fixed(PREFIX.with_name(f"suffix-{trial.name}.abi"), trial.bundle_sha))
    weights = [e[-1] for e in incoming]
    check(start_pin(initial) == trial.anchor and len(frames) == 287 and len(batch) == 41,
          "different trial anchor or length")
    check(len(weights)==6 and sum(weights)==trial.total and trial.total-weights[trial.absent]==trial.support,
          "wrong incoming roster weights")
    registration = b""
    if trial.registered:
        registration = fixed(PREFIX.with_name(f"registration-{trial.name}.abi"), trial.registration_sha)
        check(registration[499:509] == bytes.fromhex("000000060c28") + (20747).to_bytes(4, "big"),
              "wrong registration key")
    enrollment = ZERO if trial.registered else GRANT
    win, duty, link = "BlsWindow", "TrialDuties", "ShsRelay"
    lab.push(win, "constructor", trial.anchor, initial, enrollment)
    lab.push(win, "openRoster", 20746, old, seat=1)
    for start in range(0, len(frames), 12):
        lab.push(win, "relay", frames[start:start+12], seat=1 + (start // 12) % 2)
    lab.push(win, "openRoster", 20747, incoming, seat=2)
    check(lab.call(win, "head") == trial.head and lab.call(win, "authorized", 20747) == day[1], "wrong prefix")
    cfg = tagged("6529.NativeShsConfig.v1", ["bytes32"]*3 + ["uint64","uint16","uint16"], config)
    if trial.registered:
        plan = tagged("6529.RegisteredShsWindow.v1", ["bytes32"]*2, [trial.anchor, cfg])
        old_state = decode(LATEST, lab.call(win, "latest"))
        check(old_state[1:5] == (33,264,264,1) and lab.call(win, "grantPin") == ZERO,
              "expected old-day finality and native registration")
    else:
        plan = tagged("6529.LocalShsWindow.v1", ["bytes32"]*3, [trial.anchor, cfg, enrollment])
    check(lab.call(win, "plan") == plan, "different activation plan")
    init = (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes()
    expected = ZERO if trial.registered else trial.manifest
    lab.push(duty, "constructor", lab.addresses[win], expected, day, heads, init, registration)
    if trial.registered:
        # The old finalized state determines the mapping. Compare the installed
        # result with the source only after the contract has checked the proof.
        check(lab.call(duty,"manifest") == trial.manifest, "different registered manifest")
        lab.receipts[-1].update(registrationSha256=trial.registration_sha, registrationBlockRoot=hx(old_state[0]),
                                registrationHeight=old_state[3], manifest=hx(trial.manifest))
    if direct:
        link = "ShsLink"
        pin = tagged("6529.ShsLink.v1", ["bytes32"]*2, [plan, trial.manifest])
        lab.push(link, "constructor", lab.addresses[duty], pin, prior[0])
    else:
        pin = tagged("6529.ShsReplay.v1", ["bytes32"]*2, [plan, trial.manifest])
        lab.push(link, "constructor", lab.addresses[duty], pin, prior, peaks)
    lab.push("StateFacts", "constructor", lab.addresses[link], pin)
    check(lab.call(link, "bootstrap") == pin, "different starting pin")
    initial_state, = decode([STATE], lab.call(link, "latest"))
    check(initial_state[5] == 264, "different starting height")
    if trial.registered:
        check((initial_state[1], *initial_state[3:6], initial_state[7], initial_state[6]) == old_state,
              "different starting checkpoint")
        check_snapshot(initial_state, prior[0][0], old_state[0], 3 if direct else 2)
    return pin, batch, claim, weights, prior


def repeat(lab, link, data, error, accepted):
    """The original previewer retries the identical input after the replacement's receipt."""
    winner = lab.receipts[-1]
    check(winner["accepted"] and winner["preview"] in (1,2) and winner["seat"] != winner["preview"],
          "missing independent simulation")
    lab.push(link, "advance", data, seat=winner["preview"], refused=error)
    duplicate = lab.receipts[-1]
    check(duplicate["calldata"] == winner["calldata"] and duplicate["sender"] != winner["sender"]
          and not duplicate["accepted"] and lab.call(link, "latest") == accepted, "wrong duplicate result")


def replay(out, path, *, trial=ORIGINAL):
    suffix = source(path, trial)
    rows = suffix["blocks"]
    with chain() as rpc:
        lab = Lab(rpc, out)
        pin, batch, claim, weights, prior = _install(lab, False, trial)
        snapshots = {state[2]: state for state, _ in prior}
        snapshots.update({frame[0][2]: frame[0] for frame in batch})
        link = "ShsRelay"
        start = 0
        for i, stop in enumerate((9, 17, 25, 33, 41)):
            data = encode([FRAME+"[]"], [batch[start:stop]])
            answer, logs = lab.push(link, "advance", data, seat=2-i%2, preview=1+i%2)
            check(answer == lab.call(link, "latest"), "preview differs")
            end, = decode([STATE], answer)
            row = rows[stop-1]
            target = row["after"]["finalized"]
            check((end[3],end[1]) == point(target) and end[4] == end[5] == end[3]*8, "wrong finalized root")
            check_snapshot(end, snapshots[end[5]], blob(target["root"]), 2)
            check(lab.call(link, "head") == blob(row["root"]) and lab.call(link, "mix") == blob(row["mix"])
                  and lab.call(link, "finality") == encode([FFG], [finality(row)]), "different head or finality")
            checked_events(lab, logs, rows[start:stop], weights, end)
            lab.receipts[-1].update(first=288+start, last=287+stop, finalized=end[5], root=hx(end[1]))
            if stop == 25:
                check(end[1] == blob(suffix["E"]["root"]) and end[2] == blob(rows[8]["proofs"]["state_commitment"])
                      and lab.call(link, "participation", 38) == (63 ^ (1 << trial.absent)).to_bytes(32, "big")
                      and row["after"]["previous_weight"] == sum(weights) - weights[trial.absent] == trial.support,
                      "wrong absent duty")
                repeat(lab, link, data, "WrongSuccessor()", answer)
                value, events = lab.push("StateFacts", "value", end[1], NIC, claim, seat=1)
                check(not events and decode(["bool", "bytes"], value) ==
                      (True, bytes.fromhex("07040001")+int(36).to_bytes(16,"big")+int(1).to_bytes(8,"big")),
                      "different raw NIC")
            start = stop
        check(end[1] == blob(suffix["T"]["root"]) and end[5] == 312, "T not finalized")
        lab.push("StateFacts", "value", end[1], NIC, claim, seat=1, refused="WrongBlock()")
        receipts = lab.receipts
    bills = {}
    for row in receipts:
        what = row["action"] if row["accepted"] else row["refused"]
        group = bills.setdefault(what, {"calls": 0, "gas": 0, "bytes": 0})
        group["calls"] += 1
        group["gas"] += row["gas"]
        group["bytes"] += row["size"]
    return dict(chainId=31337, sourceSha256=trial.source_sha, bootstrap=hx(pin), addresses=lab.addresses, costs=bills,
                receipts=receipts, nic=36, raters=1, absent=trial.absent, total=sum(weights), votes=trial.support)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suffix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trial", choices=tuple(TRIALS), default="01", help="02 requires native registration")
    parser.add_argument("--artifacts", type=Path, default=ROOT / "work/foundry-out")
    args = parser.parse_args()
    result = replay(args.artifacts, args.suffix, trial=TRIALS[args.trial])
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
    print(result["bootstrap"], result["costs"])
