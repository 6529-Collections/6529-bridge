"""Local 31337 receipt checks for the delayed native endorsement path."""

import argparse
import json
import time
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check

from . import compact, delayed
from . import native_relay as wire
from .compact import hx, read
from .compact_cost import RATE, SEE, elapsed, send_update, tx_record
from .compact_cost import Local as Base
from .compact_delivery import observation
from .daily_cost import APP, FEED, chain
from .sepolia import arg_type, calldata, raw
from .wallet_observer import deploy

HELPER = bytes.fromhex("edc23ed5ebd4d5eb4e5b71abf845e1cd855ee61dc61a9d9953133d640ca09688")
PIN = compact.tag("DelayedClock", bytes.fromhex(delayed.START), HELPER)
WALLET = bytes.fromhex("7a108fa28e2ed10e39fbee919b8a36d829026ebd")


def fields(row):
    state = wire.state(row["state"])
    return (
        raw(row["network"]),
        raw(row["root"]),
        raw(row["stateCommitment"]),
        row["epoch"],
        row["slot"],
        row["height"],
        row["timeMs"],
        row["rule"],
        state[-1],
        state[11],
    )


class Local(Base):
    def __init__(self, b, rpc, artifacts):
        self.builder = b
        self.rpc = rpc
        self.old = 0
        self.installed = set()
        self.receipts = []
        self.pin = PIN
        helper = read(artifacts / "DelayOpenings.sol/DelayOpenings.json")
        self.contract = read(artifacts / "DelayedClock.sol/DelayedClock.json")
        (row,) = [r for r in self.contract["abi"] if r.get("name") == "latest"]
        self.output = arg_type(row["outputs"][0])
        check(
            wire.pin(b.start).hex() == delayed.START
            and keccak(raw(helper["deployedBytecode"]["object"])) == HELPER,
            "config differs",
        )
        self.deploy(helper, FEED, "state-reader")
        check(keccak(raw(rpc("eth_getCode", hx(FEED), "latest"))) == HELPER, "different helper")
        self.deploy(self.contract, APP, "verifier", b.start, hx(FEED))
        check(
            self.call("bootstrap") == PIN and self.latest()[1] == b.start[2] and self.latest()[5] == 0,
            "different genesis",
        )

    def advance(self, e, seat, *, before_send=None):
        start = time.perf_counter()
        b = self.builder
        selected, parent, starts, _, weight = b.plan(e)
        first, end = starts[0], starts[-1]
        payload = b.payload(self.old, e, self.installed)
        data = calldata(self.contract, "advance", payload)
        build_ms = elapsed(start)
        if before_send is not None:
            before_send()
        start = time.perf_counter()
        before, receipt = send_update(self.rpc, data, seat)
        sent_ms = elapsed(start)
        latest = self.latest()
        check(
            before == encode([self.output], [latest]) and latest[:10] == fields(selected), "different state"
        )
        item = tx_record(receipt, "advance", data)
        day = selected["day"]
        item.update(
            start=self.old,
            end=selected["height"],
            epoch=e,
            root=hx(latest[1]),
            state=hx(latest[2]),
            parent=parent["height"],
            targetEpoch=first["epoch"],
            target=first["height"],
            support=end["height"],
            supportEpoch=end["epoch"],
            supportSlot=end["slot"],
            weight=weight,
            active=b.lists[day]["x"],
            proofBytes=len(payload),
            buildMs=build_ms,
            submitMs=sent_ms,
        )
        expected = [
            ("Realized(uint64,bytes32,uint64,bytes32)", [e, latest[1]], [first["epoch"], raw(first["root"])]),
            (
                "Endorsed(uint64,bytes32,uint64,uint64,uint32)",
                [first["epoch"], raw(first["root"])],
                [weight, end["epoch"], participants(b, first, end)],
            ),
        ]
        next_day = wire.state(selected["state"])[12]
        if next_day != bytes(32) and not any(p.get("authorizes") == day + 1 for p in self.receipts):
            expected.append(("Authorized(uint32,bytes32,bytes32)", [day + 1], [next_day, latest[1]]))
            item["authorizes"] = day + 1
            check(self.call("authorized", day + 1) == next_day, "different authorization")
        expected.append(
            (
                "Advanced(bytes32,uint64,bytes32,uint64)",
                [latest[1], selected["height"]],
                [latest[2], selected["timeMs"]],
            )
        )
        check(len(receipt["logs"]) == len(expected), "unexpected event count")
        for i, (log, (sig, topics, values)) in enumerate(zip(receipt["logs"], expected, strict=True)):
            check(
                log["address"] == SEE
                and log["transactionHash"] == receipt["transactionHash"]
                and log["blockHash"] == receipt["blockHash"]
                and int(log["logIndex"], 16) == i
                and not log["removed"],
                "receipt identity",
            )
            check(
                log["topics"] == [hx(keccak(sig.encode())), *map(topic, topics)]
                and log["data"] == hx(b"".join(word(v) for v in values)),
                "different " + sig,
            )
        self.receipts.append(item)
        self.installed.add(day)
        self.old = selected["height"]
        return data, item

    def repeat(self, data, seat):
        account = self.rpc("eth_accounts")[seat]
        check(self.rpc("eth_chainId") == hex(31337) and seat in (0, 1), "local chain required")
        latest = self.latest()
        h = self.rpc("eth_sendTransaction", {"data": data, "from": account, "gas": hex(RATE), "to": SEE})
        for _ in range(100):
            r = self.rpc("eth_getTransactionReceipt", h)
            if r:
                break
            time.sleep(0.05)
        check(
            r
            and r["from"] == account
            and r["to"] == SEE
            and r["transactionHash"] == h
            and self.rpc("eth_getBlockByNumber", r["blockNumber"], False)["hash"] == r["blockHash"],
            "missing duplicate receipt",
        )
        check(r["status"] == "0x0" and not r["logs"], "unexpected duplicate success")
        check(self.latest() == latest, "duplicate changed state")
        return tx_record(r, "duplicate", data)


def word(x):
    return compact.word(x) if type(x) is int else x


def topic(x):
    return hx(word(x))


def participants(b, first, end):
    indices = set()
    for h in range(first["height"], end["height"]):
        for vote in b.row(h)["votes"]:
            if vote["slot"] // 8 == first["epoch"]:
                indices.update(vote["keyIndices"])
    return sum(1 << i for i in indices)


def audit(b, artifacts, epochs, samples=None, wallets=None):
    with chain() as rpc:
        feed = Local(b, rpc, artifacts)
        reader = deploy(rpc, APP, PIN, artifacts) if samples else None
        dups, observations = [], []
        for i, e in enumerate(epochs):
            seat = 1 - (i % 2)
            data, _ = feed.advance(e, seat)
            dups.append(feed.repeat(data, 1 - seat))
            if reader:
                observations.append(observation(reader, samples, wallets, WALLET, b, e))
        return {
            "bootstrap": hx(PIN),
            "deployments": feed.receipts[:2],
            "updates": feed.receipts[2:],
            "repeats": dups,
            "observations": observations,
            "reader": reader.deployment if reader else None,
        }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rows", type=Path)
    p.add_argument("openings", type=Path)
    p.add_argument("artifacts", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("epochs", type=int, nargs="+")
    p.add_argument("--samples", type=Path)
    p.add_argument("--wallets", type=Path)
    a = p.parse_args()
    check(bool(a.samples) == bool(a.wallets), "supply both sample and day directories")
    b = delayed.Builder(a.rows, a.openings)
    result = audit(b, a.artifacts, a.epochs, a.samples, a.wallets)
    with a.output.open("x", encoding="utf8") as f:
        json.dump(result, f, sort_keys=True, indent=2)
    for item in result["updates"]:
        print(item["epoch"], item["targetEpoch"], item["supportEpoch"], item["gas"], item["size"])


if __name__ == "__main__":
    main()
