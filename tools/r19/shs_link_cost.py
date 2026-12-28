"""Measure actual local receipts for a direct proof under native SHS duties.

Rehearse an initial failed relay, a replacement, a duplicate transaction
and a second advance from the new checkpoint. The caller runs a private
Prague chain using only its ephemeral accounts. There is no signing input.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import blob, check

from .daily_cost import chain, hx
from .sepolia import ROOT
from .shs_cost import (
    ADVANCED,
    NIC,
    ORIGINAL,
    PREFIX,
    STATE,
    TRIALS,
    Lab,
    check_snapshot,
    fixed,
    install,
    repeat,
    source,
)
from .shs_frames import unpack
from .shs_links import CASES, RUNS

LINK_SHA = "4ab24372a4003e5a556eed38d92a0ddc57accfc7b3a0d9c6c208aaa58b56ebda"
REGISTERED_LINK_SHA = "0978c9d2631d01d9b6c37cff341f33af59b82d08bba7ad8eb4941c579b0647bd"
ENDORSED = hx(keccak(b"Endorsed(bytes32,bytes32,uint64,uint64)"))


def check_result(lab, data, reply, logs, rows, previous, epoch):
    link = "ShsLink"
    end, = decode([STATE], reply)
    offset = epoch * 8 - 288
    e, target, terminal = [rows[offset+i] for i in (0,16,24)]
    check(reply == lab.call(link, "latest") and end[3:6] == (epoch, epoch * 8, epoch * 8)
          and end[1] == blob(e["root"]) and end[2] == blob(e["proofs"]["state_commitment"])
          and end[7] == 2 and end[-1] == 3 and target["after"]["finalized"]["root"] == e["root"],
          "wrong direct state")
    check_snapshot(end, unpack(blob(e["proofs"]["state_fields"], 420)), blob(e["root"]), 3)
    support = target["before"]["current_weight"]
    endorsing = terminal["before"]["current_weight"]
    expected = [
        ([ENDORSED, e["root"], target["root"]], encode(["uint64", "uint64"], [support, endorsing])),
        ([ADVANCED, e["root"], hx(end[5].to_bytes(32,"big"))],
         encode(["bytes32","uint64"], [end[2],end[6]])),
    ]
    receipt = lab.receipts[-1]
    for i, (log, (topics, body)) in enumerate(zip(logs, expected, strict=True)):
        check(log["address"] == lab.addresses[link] and not log["removed"] and int(log["logIndex"],16) == i
              and log["transactionHash"] == receipt["tx"] and log["blockHash"] == receipt["block"]
              and log["topics"] == topics and log["data"] == hx(body), "different native event")
    receipt.update(start=previous, end=end[5], root=e["root"], target=target["root"], support=support,
                   endorsing=endorsing, evidenceSha256=sha256(data).hexdigest(),
                   events=[dict(topics=a, data=hx(b)) for a,b in expected])
    return end


def direct(lab, rows, pin, claim, fixture):
    before, epochs, packets = decode(RUNS, fixture)
    check(list(zip(before, epochs, strict=True)) == CASES, "wrong cases")
    link = "ShsLink"
    check(lab.call(link, "bootstrap") == pin, "wrong direct bootstrap")
    for i, seat in ((1,2), (3,1)):
        check(decode([STATE],lab.call(link,"latest"))[0][5] == before[i], "wrong starting checkpoint")
        data = packets[i]
        reply, logs = lab.push(link, "advance", data, seat=seat, preview=3-seat)
        end = check_result(lab, data, reply, logs, rows, before[i], epochs[i])
        if i == 1:
            repeat(lab, link, data, "BadSequence()", reply)
            value, events = lab.push("StateFacts", "value", end[1], NIC, claim, seat=1)
            check(not events and decode(["bool","bytes"], value) == (
                True, bytes.fromhex("07040001") + (36).to_bytes(16,"big") + (1).to_bytes(8,"big")
            ), "different NIC")
        else:
            lab.push("StateFacts", "value", end[1], NIC, claim, seat=2, refused="WrongBlock()")
    return dict(chainId=31337, bootstrap=hx(pin), addresses=lab.addresses, receipts=lab.receipts)


def run(artifacts, path, *, trial=ORIGINAL):
    suffix = source(path, trial)
    packets = fixed(PREFIX.with_name(f"links-{trial.name}.abi"), REGISTERED_LINK_SHA if trial.registered else LINK_SHA)
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        pin, _, claim, _ = install(lab, direct=True, trial=trial)
        result = direct(lab, suffix["blocks"], pin, claim, packets)
        if trial.registered:
            result.update(sourceSha256=trial.source_sha, total=trial.total, absent=trial.absent,
                          votes=trial.support, nic=36, raters=1)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suffix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trial", choices=tuple(TRIALS), default="01", help="02 requires native registration")
    parser.add_argument("--artifacts", type=Path, default=ROOT / "work/foundry-out")
    args = parser.parse_args()
    results = run(args.artifacts, args.suffix, trial=TRIALS[args.trial])
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(results, out, indent=2)
    print(results["bootstrap"])
    for receipt in results["receipts"][-7:]:
        print(receipt["action"], receipt["accepted"], receipt["gas"], receipt["size"])
