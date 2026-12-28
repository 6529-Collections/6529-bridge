"""Measure only a fresh local Prague rehearsal, with no URL or wallet options."""

from dataclasses import dataclass
from hashlib import sha256

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.meter import fingerprint
from research.stock_index.index import PROFILES
from research.stock_windows.select import FIRST, ZERO
from tools.r19 import compact, delayed_cost
from tools.r19 import native_relay as wire
from tools.r19.compact import hx, read
from tools.r19.compact_cost import APP, FEED, RATE, SEE, Local
from tools.r19.sepolia import arg_type, calldata, raw

from .builder import LINK, encode_link

HELPER = bytes.fromhex(
    "3b6ac74cbdeff22eb07b11d37ed08725ecd77b5f69d1f8211ddc5583fe77b890"
)
NONE = (ZERO, 0, 0)
HELPER_INIT = "ba3951bd6a15418904ab2e5b367896a72d0cdc26f1c9982fb262c55fec824132"


@dataclass(frozen=True)
class Clock:
    start: str
    init: str
    runtime: str

    @property
    def pin(self):
        return compact.tag("DelayedClock", bytes.fromhex(self.start), HELPER)


CLOCKS = {
    "y": Clock(
        PROFILES["y"][3],
        "b65aa1d8ca57c234a4d2242ae5aa1acc51fa4a335827d033615c713a3c17247a",
        "0x7d2d8bb546721b19bd396ea80b0a1843634e1b9ab06443d1784cf6e11ccfd59b",
    ),
    "z": Clock(
        PROFILES["z"][3],
        "d49dd6b7b46345be20ca0db4d7aea0da9d37bc19765ab2760a59cf7a189fc02c",
        "0xf7eefae55fe2b0c8483ba2c3af75e40ad3cd6b89e09bedd4bfe6bfcfa0945ef9",
    ),
}
PIN, FEED_HASH = CLOCKS["y"].pin, CLOCKS["y"].runtime


class Feed(Local):
    def __init__(self, builder, rpc, artifacts):
        self.rpc = rpc
        clock = CLOCKS[builder.source.index.pin.profile]
        self.pin = clock.pin
        self.receipts = []
        helper = read(artifacts / "DelayOpenings.sol/DelayOpenings.json")
        self.contract = read(artifacts / "DelayedClock.sol/DelayedClock.json")
        (getter,) = [m for m in self.contract["abi"] if m.get("name") == "latest"]
        (verify,) = [m for m in self.contract["abi"] if m.get("name") == "verify"]
        self.output = arg_type(getter["outputs"][0])
        check(
            [arg_type(r) for r in verify["inputs"]] == ["bool", LINK],
            "wrong public ABI",
        )
        check(
            wire.pin(builder.start).hex() == clock.start
            and keccak(raw(helper["deployedBytecode"]["object"])) == HELPER,
            "wrong verifier inputs",
        )
        check(
            tuple(
                keccak(raw(c["bytecode"]["object"])).hex()
                for c in (helper, self.contract)
            )
            == (HELPER_INIT, clock.init),
            "unrecognized constructor code",
        )
        self.deploy(helper, FEED, "state-reader")
        self.deploy(self.contract, APP, "verifier", builder.start, hx(FEED))
        self.contracts = {}
        for name, address in (
            ("helper", FEED),
            ("feed", APP),
            ("evidence", self.call("verifier")[12:]),
        ):
            code = raw(rpc("eth_getCode", hx(address), "latest"))
            check(0 < len(code) <= 24576, "bad runtime size")
            self.contracts[name] = {
                "address": hx(address),
                "runtimeBytes": len(code),
                "runtimeHash": hx(keccak(code)),
            }
        check(
            self.contracts["helper"]["runtimeHash"] == hx(HELPER)
            and self.contracts["feed"]["runtimeHash"] == clock.runtime
            and self.call("bootstrap") == self.pin
            and self.latest()[1] == builder.start[2]
            and self.latest()[5] == 0
            and self.call("openings")[12:] == FEED
            and self.call("network") == builder.start[-1][0]
            and all(
                self.call("schedule", i) == s for i, s in enumerate(builder.start[4])
            ),
            "wrong deployment",
        )
        check(
            self.origin(FIRST) == (builder.start[2], 0, 0)
            and self.call("authorized", FIRST) == builder.start[-1][11],
            "wrong genesis authority",
        )

    def origin(self, day):
        return decode(["bytes32", "uint64", "uint64"], self.call("origin", day))

    def snapshot(self, day):
        return self.latest(), tuple(
            (self.call("authorized", d), self.call("installed", d), self.origin(d))
            for d in (day, day + 1)
        )

    def storage(self):
        return self.rpc("eth_getProof", SEE, [], "latest")["storageHash"]

    def data(self, link, staging):
        return calldata(
            self.contract, "prepare" if staging else "advance", encode_link(link)
        )

    def refuse(self, data, error, seat):
        tx = {
            "to": SEE,
            "data": data,
            "from": self.rpc("eth_accounts")[seat],
            "gas": hex(RATE),
        }
        check(
            self.rpc(
                "eth_call", tx, "latest", expected_error=hx(keccak(error.encode())[:4])
            ),
            "wrong local refusal",
        )


def save(rpc, work, item, *, error=None):
    """Capture the actual mined bytes separately for offline fork comparisons."""
    tx = rpc("eth_getTransactionByHash", item["tx"])
    receipt = rpc("eth_getTransactionReceipt", item["tx"])
    data = raw(tx["input"])
    check(
        tx["hash"] == receipt["transactionHash"] == item["tx"]
        and tx["blockHash"] == receipt["blockHash"] == item["block"]
        and item["gas"] == int(receipt["gasUsed"], 16) <= int(tx["gas"], 16) == RATE
        and item["sender"] == tx["from"]
        and item["size"] == len(data)
        and hx(keccak(data)) == item["calldata"]
        and tx["to"] == (None if item["contract"] else SEE),
        "inconsistent receipt",
    )
    name = f"transactions/{item['number']}.bin"
    with (work / name).open("xb") as f:
        f.write(data)
    block = rpc("eth_getBlockByNumber", receipt["blockNumber"], False)
    check(
        block["hash"] == receipt["blockHash"] and block["transactions"] == [item["tx"]],
        "unrelated block",
    )
    item.update(
        to=tx["to"],
        gasLimit=RATE,
        nonce=int(tx["nonce"], 16),
        dataFile=name,
        sha256=sha256(data).hexdigest(),
        timestamp=int(block["timestamp"], 16),
        zero=len(data) - item["nonzero"],
        receiptSha256=fingerprint(receipt),
        status=int(receipt["status"], 16),
        logs=[
            {k: r[k] for k in ("address", "topics", "data")} for r in receipt["logs"]
        ],
    )
    if item["contract"]:
        item["runtimeHash"] = hx(
            keccak(raw(rpc("eth_getCode", item["contract"], "latest")))
        )
    check(bool(item["status"]) == (error is None), "unexpected transaction status")
    if error:
        item["revertSelector"] = hx(keccak(error.encode())[:4])
    return item


def event_fields(selection, staging, row):
    s = selection
    root = raw(s["root"])
    target = raw(s["targetRoot"])
    expected = [
        (
            "Realized(uint64,bytes32,uint64,bytes32)",
            [s["epoch"], root],
            [s["targetEpoch"], target],
        ),
        (
            "Endorsed(uint64,bytes32,uint64,uint64,uint32)",
            [s["targetEpoch"], target],
            [s["weight"], s["supportEpoch"], s["participants"]],
        ),
    ]
    if staging:
        expected.append(
            (
                "Authorized(uint32,bytes32,bytes32)",
                [s["day"] + 1],
                [raw(s["next"]), root],
            )
        )
    else:
        expected.append(
            (
                "Advanced(bytes32,uint64,bytes32,uint64)",
                [root, row["height"]],
                [raw(row["stateCommitment"]), row["timeMs"]],
            )
        )
    return [
        {
            "address": SEE,
            "topics": [hx(keccak(sig.encode())), *map(delayed_cost.topic, topics)],
            "data": hx(b"".join(map(delayed_cost.word, body))),
        }
        for sig, topics, body in expected
    ], [sig.split("(")[0] for sig, _, _ in expected]


def check_logs(receipt, item, selection, staging, row):
    expected, names = event_fields(selection, staging, row)
    check(len(receipt["logs"]) == len(expected), "unexpected event count")
    for n, (log, fields) in enumerate(zip(receipt["logs"], expected, strict=True)):
        check(
            log["transactionHash"] == item["tx"]
            and log["blockHash"] == item["block"]
            and int(log["logIndex"], 16) == n
            and not log["removed"],
            "unbound event",
        )
        check(
            all(log[k] == v for k, v in fields.items()),
            "different " + names[n],
        )
    return names


def confirm(v, row, selection, receipt, preview, item, staging, initial):
    tip = v.latest()
    day = selection["day"]
    item["events"] = check_logs(receipt, item, selection, staging, row)
    check(
        v.call("authorized", day)
        == raw(selection["roster"])
        == v.call("installed", day),
        "installed roster differs",
    )
    if staging:
        check(
            not preview
            and tip == initial
            and v.call("authorized", day + 1) == raw(selection["next"]) != ZERO
            and v.origin(day + 1)
            == (raw(selection["root"]), selection["height"], selection["epoch"])
            and v.call("installed", day + 1) == ZERO,
            "intermediate checkpoint or wrong origin",
        )
    else:
        check(
            preview == encode([v.output], [tip])
            and tip[:10] == delayed_cost.fields(row)
            and v.origin(day + 1) == NONE
            and v.call("authorized", day + 1) == ZERO,
            "wrong publication",
        )
    item["acceptedHeight"] = tip[5]
    item["returnBytes"] = hx(preview)
    item["acceptedRoot"] = hx(tip[1])
    item["acceptedState"] = hx(tip[2])
