"""Compare sparse updates using real receipts on a fresh local Prague Anvil.

The inputs come from a pinned offline devnet. A simulation by one test account
and delivery by another exercise identical evidence on every update. No
external chain, signing keys, network options or live funds are used.
"""

from __future__ import annotations

import argparse
import json
import time
from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check

from . import native_relay as wire
from .compact import Builder, hx, pin, read
from .daily_cost import APP, FEED, chain, send
from .sepolia import arg_type, calldata, raw

RATE = 16_000_000
SEE = hx(APP)


def elapsed(t):
    return round((time.perf_counter() - t) * 1e3, 3)


def simple(tx):
    return {
        "tx": tx["transactionHash"],
        "number": int(tx["blockNumber"], 16),
        "block": tx["blockHash"],
        "gas": int(tx["gasUsed"], 16),
        "sender": tx["from"],
        "contract": tx["contractAddress"],
    }


def tx_receipt(rpc):
    (hash,) = rpc("eth_getBlockByNumber", "latest", False)["transactions"]
    return rpc("eth_getTransactionReceipt", hash)


def tx_record(receipt, action, data):
    b = raw(data)
    return dict(
        **simple(receipt),
        action=action,
        size=len(b),
        nonzero=len(b) - b.count(0),
        calldata=hx(keccak(b)),
    )


def local_call(rpc, to, data):
    return raw(rpc("eth_call", {"to": hx(to), "data": data}, "latest"))


def send_update(rpc, data, seat):
    check(
        rpc("eth_chainId") == hex(31337) and seat in (0, 1), "isolated devnet required"
    )
    account = rpc("eth_accounts")[seat]
    other = rpc("eth_accounts")[1 - seat]
    tx = {"data": data, "from": other, "gas": hex(RATE), "to": SEE}
    before = raw(rpc("eth_call", tx, "latest"))
    tx["from"] = account
    tid = rpc("eth_sendTransaction", tx)
    for _ in range(100):
        receipt = rpc("eth_getTransactionReceipt", tid)
        if receipt:
            break
        time.sleep(0.05)
    check(receipt is not None, "receipt timeout")
    check(
        receipt["status"] == "0x1"
        and receipt["from"] == account
        and receipt["to"] == SEE
        and receipt["transactionHash"] == tid
        and rpc("eth_getBlockByNumber", receipt["blockNumber"], False)["hash"]
        == receipt["blockHash"],
        "destination receipt",
    )
    return before, receipt


class Local:
    def __init__(self, b, rpc, old, artifacts, *, recovery=False):
        self.builder = b
        self.rpc = rpc
        self.old = old
        if b.slot_ms == wire.STOCK_SLOT_MS:
            label = "RecoveryLink.sol/RecoveryClock" if recovery else "ClockLink.sol/ClockLink"
            helper = read(artifacts / "ClockLink.sol/ClockOpenings.json")
        else:
            check(b.slot_ms == wire.DEFAULT_SLOT_MS, "unknown verifier clock")
            label = "RecoveryLink.sol/RecoveryLink" if recovery else "CompactLink.sol/CompactLink"
            helper = read(artifacts / "LinkProofs.sol/LinkProofs.json")
        self.contract = read(artifacts / (label + ".json"))
        (row,) = [r for r in self.contract["abi"] if r.get("name") == "latest"]
        self.output = arg_type(row["outputs"][0])
        helper_hash = keccak(raw(helper["deployedBytecode"]["object"]))
        self.pin = pin(b.start, b.anchor(old), helper_hash)
        self.receipts = []
        self.installed = set()
        self.deploy(helper, FEED, "state-reader")
        check(
            keccak(raw(rpc("eth_getCode", hx(FEED), "latest"))) == helper_hash,
            "helper mismatch",
        )
        self.deploy(
            self.contract, APP, "verifier", self.pin, b.start, b.anchor(old), hx(FEED)
        )
        check(self.call("bootstrap") == self.pin, "bootstrap")
        initial = self.latest()
        check(
            initial[1] == (raw(self.builder.row(old)["root"]) if old else b.start[2])
            and initial[5] == old,
            "initial root",
        )

    def call(self, method, *args):
        return local_call(self.rpc, APP, calldata(self.contract, method, *args))

    def latest(self):
        (row,) = decode([self.output], self.call("latest"))
        return row

    def deploy(self, artifact, destination, label, *args):
        data = (
            calldata(artifact, "constructor", *args)
            if args
            else artifact["bytecode"]["object"]
        )
        check(len(raw(data)) <= 49152, "init size " + str(len(raw(data))))
        send(self.rpc, label, data, destination)
        self.receipts.append(tx_record(tx_receipt(self.rpc), label, data))

    def advance(self, epochs, seat, *, before_send=None):
        build = time.perf_counter()
        b = self.builder
        installed = self.installed.copy()
        payload, h = b.make(self.old, epochs, installed)
        data = calldata(self.contract, "advance", payload)
        build_ms = elapsed(build)
        if before_send is not None:
            before_send()
        start = time.perf_counter()
        before, receipt = send_update(self.rpc, data, seat)
        sent_ms = elapsed(start)
        check(before == self.call("latest"), "preview differs")
        latest = self.latest()
        row = b.row(h)
        check(
            latest[:10]
            == (
                raw(row["network"]),
                raw(row["root"]),
                raw(row["stateCommitment"]),
                row["epoch"],
                row["slot"],
                h,
                row["timeMs"],
                row["rule"],
                wire.state(row["state"])[-1],
                wire.state(row["state"])[11],
            ),
            "wrong accepted fields",
        )
        item = tx_record(receipt, "advance", data)
        item.update(
            start=self.old,
            end=h,
            links=epochs,
            state=hx(latest[2]),
            root=hx(latest[1]),
            proofBytes=len(payload),
            proofSha256=sha256(payload).hexdigest(),
            buildMs=build_ms,
            sendMs=sent_ms,
            tests=["preview from alternate sender"],
            votes=[],
            authorizations=[],
            realized=[],
        )
        advanced = []
        for i, log in enumerate(receipt["logs"]):
            check(
                log["address"] == SEE
                and log["transactionHash"] == receipt["transactionHash"]
                and log["blockHash"] == receipt["blockHash"]
                and int(log["logIndex"], 16) == i
                and not log["removed"],
                "different local receipt log",
            )
            topic, *values = log["topics"]
            n = raw(log["data"])
            if topic == hx(
                keccak(b"Justified(uint64,bytes32,uint64,uint64,uint64,uint64)")
            ):
                check(len(values) == 2 and len(n) == 128, "vote encoding")
                votes = decode(["uint64"] * 4, n)
                item["votes"].append([int(values[0], 16), values[1], *votes])
            elif topic == hx(keccak(b"Realized(uint64,bytes32,bytes32,bytes32)")):
                check(len(values) == 2 and len(n) == 64, "realization encoding")
                item["realized"].append(
                    [int(values[0], 16), values[1], hx(n[:32]), hx(n[32:])]
                )
            elif topic == hx(keccak(b"Authorized(uint32,bytes32,bytes32)")):
                # All three fields, including the old authorizing block,
                # are indexed. The data field of this event is empty.
                check(len(values) == 3 and not n, "authorization encoding")
                day = int(values[0], 16)
                check(item["realized"] and item["realized"][-1][1] == values[2], "authorization origin")
                source = b.row(b.records[item["realized"][-1][0]]["height"])
                fields = wire.state(source["state"])
                check(
                    day == source["day"] + 1 and raw(values[1]) == fields[12]
                    and fields[13] == (day - wire.FIRST_DAY) * wire.slots_per_day(b.slot_ms)
                    and self.call("authorized", day) == fields[12],
                    "authorization differs from the old state",
                )
                item["authorizations"].append([day, values[1], values[2]])
            elif topic == hx(keccak(b"Advanced(bytes32,uint64,bytes32,uint64)")):
                check(len(values) == 2 and len(n) == 64, "advance encoding")
                advanced.append(
                    (values[0], int(values[1], 16), decode(["bytes32", "uint64"], n))
                )
            else:
                raise ValueError("unknown event")
        check(
            advanced == [(row["root"], h, (latest[2], row["timeMs"]))]
            and [v[0] - 2 for v in item["votes"]] == list(epochs),
            "event sequence",
        )
        for r, v in zip(item["realized"], item["votes"], strict=True):
            check(
                v[1] == r[3] and b.records[r[0]]["root"] == r[1],
                "realization was not endorsed",
            )
        preview = self.rpc("eth_accounts")[1 - seat]
        self.rpc(
            "eth_call",
            {"to": SEE, "data": data, "from": preview},
            "latest",
            expected_error=hx(keccak(b"BadSequence()")[:4]),
        )
        check(self.latest() == latest, "replayed")
        item["tests"].append("duplicate refused")
        self.old = h
        self.installed = installed
        self.receipts.append(item)


def run(b, old, work, artifacts):
    with chain() as rpc:
        verifier = Local(b, rpc, old, artifacts)
        for i, epochs in enumerate(work):
            verifier.advance(epochs, (i + 1) % 2)
        return {
            "source": b.profile["name"],
            "slotMs": b.slot_ms,
            "bootstrap": hx(verifier.pin),
            "receipts": verifier.receipts,
            "totalGas": sum(r["gas"] for r in verifier.receipts),
            "totalSize": sum(r["size"] for r in verifier.receipts),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("openings", type=Path)
    parser.add_argument("anchor_height", type=int)
    parser.add_argument(
        "updates",
        nargs="+",
        help="One argument per transaction. Separate link epochs within a transaction by commas.",
    )
    parser.add_argument("--artifacts", type=Path, default=Path("work/foundry-out"))
    parser.add_argument("--slot-ms", choices=wire.SLOT_MS, default=wire.DEFAULT_SLOT_MS, type=int)
    args = parser.parse_args()
    work = [[int(s) for s in item.split(",")] for item in args.updates]
    b = Builder(args.export, args.openings, slot_ms=args.slot_ms)
    print(json.dumps(run(b, args.anchor_height, work, args.artifacts), indent=2))


if __name__ == "__main__":
    main()
