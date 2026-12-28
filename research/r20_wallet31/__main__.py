"""Compare independent publication, app consumption and atomic rollback on Prague."""

import json
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_large_meter.evidence import read
from research.r20_resume.archive import CONTROLLER, payload
from research.r20_resume.host import code
from tools.r19.daily_cost import chain
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import STATE, hx, raw

from .lab import RUN, START, WITNESS, evidence, inputs, send, setup

READER = "0x9a676e781a523b5d0c0e43731313a708cb607508"
CODE = "0x1bf134d5a95134b12fb9a57efe9fd0c6d76d67c12c4d9d0a79b44a668ff3bc69"
TWO_HOURS = 7_200_000
ZERO = bytes(32)


def replace(row, idx, val):
    return (*row[:idx], val, *row[idx + 1 :])


def error(name):
    if name == "depth":
        return "0x08c379a0" + encode(["string"], [name]).hex()
    return hx(keccak((name + "()").encode())[:4])


class Exercise:
    def __init__(self, rpc, folder, run, w, ctr):
        self.rpc, self.ctr = rpc, ctr
        self.rows = []
        self.w = w
        self.accounts = rpc("eth_accounts")
        addr, deployed = setup(rpc, folder, run, w, ctr)
        check(
            addr == READER and code(rpc, addr, "latest") == CODE, "deployment mismatch"
        )
        self.reader = addr
        self.deployed = int(deployed["gasUsed"], 16)
        self.current = w["samples"]["6064"]
        self.cases = self.current["cases"]
        self.args, self.value = evidence(w, self.cases[0], ctr)
        self.row = run["receipts"][-2]
        self.packet = payload(folder, self.row)
        check(self.packet[:4] == keccak(b"catchUp(bytes,bytes)")[:4], "publication")
        self.jump = read(["bytes", "bytes"], self.packet[4:])
        _, _, wallet, h, _ = self.args
        self.query = wallet, h[0], h[1], TWO_HOURS
        self.obs = hx(
            keccak(b"observation(bytes32)")[:4] + raw(self.current["blockRoot"])
        )
        self.anchor = self.observed()
        check(self.anchor == hx(ZERO), "already remembered")
        self.storage = self.fingerprint()

    def fingerprint(self):
        return self.rpc("eth_getProof", CONTROLLER, [], "latest")["storageHash"]

    def observed(self):
        return self.rpc("eth_call", {"to": CONTROLLER, "data": self.obs}, "latest")

    def call(self, label, packet, expected, *, to=READER, seat=4, refusal=None):
        err = error(refusal) if refusal else None
        before = self.fingerprint()
        preview = self.rpc(
            "eth_call",
            {
                "from": self.accounts[seat],
                "to": to,
                "data": packet,
                "gas": hex(16_000_000),
            },
            "latest",
            expected_error=err,
        )
        check(preview == (True if refusal else expected), f"preview {label}")
        rc = send(self.rpc, to, packet, seat=seat, ok=not refusal)
        after = self.fingerprint()
        if refusal:
            check(not rc["logs"] and before == after, "failed call changed state")
        elif label not in ("publish", "atomic"):
            check(before == after and not rc["logs"], "read changed state")
        header = self.rpc("eth_getBlockByHash", rc["blockHash"], False)
        row = {
            "label": label,
            "number": int(rc["blockNumber"], 16),
            "block": rc["blockHash"],
            "tx": rc["transactionHash"],
            "sender": rc["from"],
            "to": to,
            "timestamp": int(header["timestamp"], 16),
            "bytes": len(raw(packet)),
            "calldataSha256": sha256(raw(packet)).hexdigest(),
            "gas": int(rc["gasUsed"], 16),
            "storageHash": after,
            "result": err or preview,
            "refusal": refusal,
            "logs": rc["logs"],
        }
        self.rows.append(row)
        print(label, row["number"], row["gas"], row["block"], flush=True)
        return row

    def view(self, *args):
        return calldata(self.ctr, "walletAtExport", *args)

    def packet_for(self, atomic, *, query=None, args=None, jump=None):
        o, s, _, h, p = args or self.args
        parts = [query or self.query, o, s, h, p]
        if atomic:
            return calldata(self.ctr, "catchUpAndRead", *(jump or self.jump), *parts)
        return calldata(self.ctr, "readLatest", *parts)

    def separate(self):
        self.call("unpublished", self.cases[0]["calldata"], None, refusal="Unavailable")
        check(self.rpc("evm_revert", self.start), "restore start")
        self.start = self.rpc("evm_snapshot")
        self.call(
            "publish",
            hx(self.packet),
            hx(encode([STATE], [self.args[0][0]])),
            to=CONTROLLER,
            seat=self.row["seat"],
        )
        check(self.observed() == self.current["observationCommitment"], "published")
        self.final = self.fingerprint()
        for i, c in enumerate(self.cases):
            args, value = evidence(self.w, c, self.ctr)
            entry = self.call(f"wallet-{i}", c["calldata"], value)
            query = replace(self.query, 0, args[2])
            self.call(
                f"recent-{i}", self.packet_for(False, query=query, args=args), value
            )
            check(entry["result"] == value, "historical")
        self.refusals()

    def refusals(self):
        o, s, addr, h, p = self.args
        for old in ("264", "5736", "6024"):
            for i, c in enumerate(self.w["samples"][old]["cases"]):
                evidence(self.w, c, self.ctr)
                self.call(
                    f"unpublished-{old}-{i}", c["calldata"], None, refusal="Unavailable"
                )
        old, _ = evidence(self.w, self.w["samples"]["5736"]["cases"][0], self.ctr)
        bad = [
            ("state", (o, replace(s, 8, ZERO), addr, h, p), "WrongState"),
            ("prior-state", (o, old[1], addr, h, p), "WrongState"),
            ("prior-cycle", (o, s, addr, old[3], old[4]), "WrongExport"),
            ("clock", (replace(o, 2, o[2] + 1), s, addr, h, p), "Unavailable"),
            ("address", (o, s, self.accounts[9], h, p), "WrongExport"),
            ("missing-address", (o, s, bytes(20), h, p), "WrongWallet"),
            (
                "amount",
                (o, s, addr, h, replace(p, 0, replace(p[0], 2, p[0][2] + 1))),
                "WrongExport",
            ),
            ("position", (o, s, addr, h, replace(p, 1, 1)), "WrongExport"),
            ("limit", (o, s, addr, h, replace(p, 1, h[5])), "WrongWallet"),
            ("short", (o, s, addr, h, replace(p, 2, p[2][:-1])), "depth"),
            ("long", (o, s, addr, h, replace(p, 2, p[2] + (ZERO,))), "depth"),
            (
                "path",
                (o, s, addr, h, replace(p, 2, replace(p[2], 0, ZERO))),
                "WrongExport",
            ),
        ]
        for i, t in enumerate(h):
            if i == 5:
                bad.append(
                    ("header-5", (o, s, addr, replace(h, 5, t - 1), p), "WrongExport")
                )
                continue
            mod = t + 1 if isinstance(t, int) else keccak(t)
            bad.append(
                (f"header-{i}", (o, s, addr, replace(h, i, mod), p), "WrongExport")
            )
        for label, a, err in bad:
            self.call(label, self.view(*a), None, refusal=err)
        for i, val in ((1, h[0] - 1), (2, ZERO), (3, 0)):
            self.call(
                f"demand-{i}",
                self.packet_for(False, query=replace(self.query, i, val)),
                None,
                refusal="Stale",
            )
        self.rpc("evm_setNextBlockTimestamp", (s[3] + TWO_HOURS) // 1000)
        self.rpc("evm_mine")
        age = (
            int(self.rpc("eth_getBlockByNumber", "latest", False)["timestamp"], 16)
            * 1000
            - s[3]
        )
        check(age == TWO_HOURS, "clock edge")
        check(
            self.rpc(
                "eth_call", {"to": READER, "data": self.packet_for(False)}, "latest"
            )
            == self.value,
            "inclusive age",
        )
        self.call(
            "expired",
            self.packet_for(False, query=replace(self.query, 3, age - 1)),
            None,
            refusal="Stale",
        )
        self.rpc("evm_increaseTime", 1)
        self.rpc("evm_mine")
        self.call("aged", self.packet_for(False), None, refusal="Stale")
        self.call("historical", self.cases[0]["calldata"], self.value)

    def atomic(self):
        check(
            self.rpc("evm_revert", self.start) and self.fingerprint() == self.storage,
            "restore",
        )
        for i, (changes, err) in enumerate(
            (
                ({"query": replace(self.query, 0, self.accounts[8])}, "WrongExport"),
                ({"query": replace(self.query, 3, 1)}, "Stale"),
                (
                    {
                        "args": evidence(
                            self.w, self.w["samples"]["6024"]["cases"][0], self.ctr
                        )[0]
                    },
                    "WrongCheckpoint",
                ),
            )
        ):
            self.call(
                f"rollback-{i}", self.packet_for(True, **changes), None, refusal=err
            )
            check(
                self.fingerprint() == self.storage and self.observed() == self.anchor,
                "rollback",
            )
        good = self.call("atomic", self.packet_for(True), self.value, seat=6)
        check(
            self.observed() == self.current["observationCommitment"]
            and self.fingerprint() == self.final,
            "publication differs",
        )
        event = good["logs"][-1]
        check(
            event["address"] == READER
            and event["topics"]
            == [
                hx(keccak(b"ExportRead(bytes32,address,uint32,uint64)")),
                self.current["blockRoot"],
                hx(encode(["address"], [self.query[0]])),
                hx(encode(["uint32"], [self.query[1]])),
            ]
            and event["data"] == hx(encode(["uint64"], [self.args[4][0][2]])),
            "wallet log",
        )
        self.call("repeat", self.packet_for(True), None, refusal="BadSequence")
        self.call(
            "reuse",
            self.cases[1]["calldata"],
            evidence(self.w, self.cases[1], self.ctr)[1],
        )

    def run(self):
        self.start = self.rpc("evm_snapshot")
        self.separate()
        self.atomic()
        return {
            "reader": READER,
            "runtime": CODE,
            "controller": CONTROLLER,
            "run": RUN,
            "witness": WITNESS,
            "deploy": self.deployed,
            "rows": self.rows,
        }


def main():
    parser = ArgumentParser()
    for item in ("folder", "witness", "output"):
        parser.add_argument(item, type=Path)
    a = parser.parse_args()
    check(not a.output.exists(), "new file required")
    run, w, ctr = inputs(a.folder, a.witness)
    with chain(timestamp=START) as rpc:
        report = Exercise(rpc, a.folder, run, w, ctr).run()
    with a.output.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(report, stream, sort_keys=True, indent=2)
        stream.write("\n")
    print(sha256(a.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
