"""Replay the sealed Prague 1,000-seat journal, replacing only the two reader deployments."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import sleep

from eth_abi import decode, encode
from eth_hash.auto import keccak
from reader.codec import check
from research.windows_job import bound_windows_job
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata, raw
from tools.r19.shs_cost import Lab, NIC, fixed
from . import install
from .build import BASE, guard

SOURCE = Path("../finality/ordered-delivery/n1000")
PIN = "3a498b9282c69ab8ac87ea29a301d4e3fea036ba4bdf53c7f875cf91e59d16e9"


def run(label):
    guard()
    check(label.isalnum(), "expected a build label")
    out = BASE / label
    report = json.loads(fixed(SOURCE / "result.json", PIN))
    calls = [json.loads(line) for line in fixed(SOURCE / "calls.jsonl", report["callsSha256"]).splitlines()]
    old_app = report["addresses"]["QuorumRead"]
    link = report["addresses"]["SliceLink"]
    expected = encode(["bytes32", "int128", "uint64"], [raw(report["selected"]), 36, 1])
    check(len(calls) == 104 and report["seats"] == 1000, "different receipt sample")
    changed = {}
    with chain() as rpc:
        lab = Lab(rpc, out/"out")
        for number, c in enumerate(calls, 1):
            check(c["chainId"] == "0x7a69" and c["value"] == "0x0" and c["index"] == number
                  and c["from"] in lab.users and c["gas"] == hex(16_000_000), "non-local journal entry")
            if c["action"] == "StateFacts.constructor":
                install(lab, link, raw(report["bootstrap"]))
                continue
            if c["action"] == "QuorumRead.constructor":
                continue
            tx = {"from": c["from"], "gas": c["gas"], "data": c["input"]}
            consumer = c["to"] == old_app
            if c["to"]:
                tx["to"] = lab.addresses["QuorumRead"] if consumer else c["to"]
            if c["action"] == "QuorumRead.deliver":
                check(raw(rpc("eth_call", tx, "latest")) == expected, "different NIC simulation")
            if c["action"] in ("wrong-nic", "wrong-raters", "wrong-claim"):
                reason = "InvalidProof()" if c["action"] == "wrong-claim" else "WrongClaim()"
                rpc("eth_call", tx, "latest", expected_error=hx(keccak(reason.encode())[:4]))
            digest = rpc("eth_sendTransaction", tx)
            for _ in range(100):
                receipt = rpc("eth_getTransactionReceipt", digest)
                if receipt:
                    break
                sleep(0.03)
            check(receipt and receipt["transactionHash"] == digest and receipt["to"] == tx.get("to")
                  and receipt["from"] == tx["from"] and receipt["contractAddress"] == c["created"]
                  and receipt["status"] == hex(int(c["success"]))
                  and (c["success"] or not receipt["logs"]), "different receipt "+c["action"])
            gas = int(receipt["gasUsed"], 16)
            if consumer:
                changed[c["action"]] = dict(before=c["gasUsed"], after=gas, delta=gas-c["gasUsed"])
            else:
                check(gas == c["gasUsed"], "unexpected upstream gas change "+c["action"])
            if c["action"] == "QuorumRead.deliver":
                root = raw(report["selected"])
                _, proof, _, _ = decode(["bytes", "bytes", "int128", "uint64"], raw(c["input"])[4:])
                check(lab.call("QuorumRead", "read", root, proof) == expected[32:], "wrong consumer read")
                check(int.from_bytes(proof[70:74], "big") == 2, "wrong historical rule")
                # This rule predates the general typed rating policy. The application
                # uses the exact historical key and profiled record via value().
                typed = calldata(lab.artifacts["StateFacts"], "rating", root, NIC[3:35], 2, bytes(32), proof)
                rpc("eth_call", {"to": lab.addresses["StateFacts"], "data": typed}, "latest",
                    expected_error=hx(keccak(b"UnsupportedRule()")[:4]))
                present, value = decode(["bool", "bytes"], lab.call("StateFacts", "value", root, NIC, proof))
                check(present and value == bytes.fromhex("07040001")+int(36).to_bytes(16, "big")
                      + int(1).to_bytes(8, "big"), "wrong historical record")
                seen = [log for log in receipt["logs"] if log["address"] == tx["to"]]
                check(len(seen) == 1 and seen[0]["topics"] == [
                    hx(keccak(b"Observed(bytes32,bytes32,int128,uint64)")), hx(root), hx(NIC[3:35])]
                    and raw(seen[0]["data"]) == expected[32:], "wrong observed event")
        deployments = {}
        for name, r in zip(("ProofOpening", "StateFacts", "QuorumRead"), lab.receipts, strict=True):
            code = raw(rpc("eth_getCode", lab.addresses[name], "latest"))
            deployments[name] = dict(runtime=len(code), gas=r["gas"], size=r["size"],
                                     sha256=sha256(code).hexdigest())
    summary = dict(deployments=deployments, consumer=changed,
                   update_gas=report["metrics"]["update"]["gas"]+changed["QuorumRead.deliver"]["delta"],
                   refused=sum(1 for c in calls if not c["success"]))
    (out/"prague.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    guard()
    print(summary)


if __name__ == "__main__":
    bound_windows_job()
    parser = argparse.ArgumentParser()
    parser.add_argument("label")
    run(parser.parse_args().label)
