"""Two closed, synthetic profiles on fresh isolated Anvil instances only."""

import json
import os
import sys
from hashlib import sha256
from pathlib import Path
from time import sleep
from unittest.mock import patch

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import ROOT
from research.stock_index import Pin
from research.stock_recovery import meter
from research.stock_recovery import run as baseline
from tools.r19.compact import hx, read
from tools.r19.compact_cost import APP, FEED, RATE, tx_record
from tools.r19.sepolia import arg_type, calldata, raw

from .build import MODULE_PIN, MODULES, SIZES, budget
from .creation import CUT, LENGTH, SENDER, address, assemble, fragment

FINALITY = Path(
    os.environ.get("STOCK_SMALL_INPUTS", ROOT.parent / "finality")
).resolve()
WORK = Path(os.environ.get("STOCK_SMALL_WORK", FINALITY / "stock-small")).resolve()
PINS = {
    "y": (
        "day30",
        "06a72ee029aab786f8ff8c7a2343ec9f89061363727369d4f2f3e9a12ba950cd",
        "848577511cb0137ef7277ee10ad9c85614b1fd6c9c77050411e91b21ace5816c",
    ),
    "z": (
        "z13",
        "0e36f6236f45ea939b3bc98b5892332ea145400067f0b3014a7bda8bc56165ae",
        "cf633e9224a4be5ad8b0677844c36a6ac9b8e9dc2c2e17a9c7d9c9d6d163fcc4",
    ),
}
GETTERS = (
    "bodies",
    "signatures",
    "verifier",
    "lists",
    "priorCheck",
    "frames",
    "suffix",
    "pipeline",
)
RUNTIME = {
    "y": "0x03333fedd03d6fa6770e4bf5ac06e01255fb0bf5dc5d7fc3a1ea9b3de3e74707",
    "z": "0x9f59b4ea8097e1f6ae5f341df79c09ae9b46c430403cc27036159efb22e97bfa",
}


def checked(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest, "changed file " + str(path))
    return data


def reference(profile, negative=False):
    name, positive, failure = PINS[profile]
    folder = FINALITY / "stock-recovery" / name / ("negative" if negative else "")
    return folder, json.loads(
        checked(folder / "run.json", failure if negative else positive)
    )


def original_args(profile):
    path, report = reference(profile)
    entry = report["transactions"][1]
    data = checked(path / entry["dataFile"], entry["sha256"])
    clock = meter.CLOCKS[profile]
    check(
        keccak(data[:-1856]).hex() == clock.init
        and keccak((32).to_bytes(32, "big") + data[-1792:]).hex() == clock.start
        and data[-1856:-1792] == (64).to_bytes(32, "big") + FEED.rjust(32, b"\0"),
        "previous constructor",
    )
    return data[-1792:]


def compiled(work, profile):
    sizes = json.loads(checked(work / "sizes.json", SIZES[profile]))
    result = {}
    for name, row in sizes.items():
        obj = read(
            work / "work/foundry-out" / (row["unit"] + ".sol") / (name + ".json")
        )
        for k, pin in [("bytecode", "creation"), ("deployedBytecode", "hash")]:
            check(
                keccak(raw(obj[k]["object"])).hex() == row[pin],
                "changed bytecode " + name,
            )
        result[name] = obj
    return result


class Feed(meter.Feed):
    """Replace only the constructor sequence. Inherit the sealed query and delivery ABI."""

    def deploy_one(self, label, key, init, seat, nonce, expected=None):
        rpc = self.rpc
        sender = rpc("eth_accounts")[seat]
        dest = address(raw(sender), nonce)
        tx = dict(data=hx(init), gas=hex(RATE), **{"from": sender})
        check(
            rpc("eth_chainId") == "0x7a69"
            and len(init) <= 49152
            and rpc("eth_getTransactionCount", sender, "latest") == hex(nonce),
            "wrong local deployment",
        )
        preview = raw(rpc("eth_call", tx, "latest"))
        check(
            0 < len(preview) <= 24576 and (expected is None or preview == expected),
            "creation " + key,
        )
        tid = rpc("eth_sendTransaction", tx)
        for _ in range(100):
            receipt = rpc("eth_getTransactionReceipt", tid)
            if receipt:
                break
            sleep(0.05)
        check(
            receipt
            and receipt["status"] == "0x1"
            and receipt["contractAddress"] == hx(dest)
            and receipt["transactionHash"] == tid
            and raw(rpc("eth_getCode", hx(dest), "latest")) == preview,
            "deployed code " + key,
        )
        self.contracts[key] = {
            "address": hx(dest),
            "runtimeHash": hx(keccak(preview)),
            "runtimeBytes": len(preview),
        }
        self.receipts.append(tx_record(receipt, label, hx(init)))
        return dest

    def refusal(self, init, error):
        tx = {"from": self.rpc("eth_accounts")[0], "gas": hex(RATE), "data": hx(init)}
        check(
            self.rpc("eth_call", tx, "latest", expected_error=error),
            "constructor accepted",
        )

    def __init__(self, builder, rpc, work, profile=None):
        self.rpc, self.contracts, self.receipts = rpc, {}, []
        if profile is None:
            profile = builder.source.index.pin.profile
        clock = meter.CLOCKS[profile]
        self.pin = clock.pin
        arts = compiled(work, profile)
        self.contract = arts["DelayedClock"]
        (getter,) = [m for m in self.contract["abi"] if m.get("name") == "latest"]
        (verify,) = [m for m in self.contract["abi"] if m.get("name") == "verify"]
        self.output = arg_type(getter["outputs"][0])
        check([arg_type(r) for r in verify["inputs"]] == ["bool", meter.LINK], "ABI")
        runtime = raw(arts["DelayOpenings"]["deployedBytecode"]["object"])
        check(
            len(runtime) == LENGTH
            and keccak(runtime) == meter.HELPER
            and meter.wire.pin(builder.start).hex() == clock.start,
            "source inputs",
        )

        pieces = [
            self.deploy_one(
                "piece", "piece" + str(i), fragment(chunk), SENDER, i, b"\0" + chunk
            )
            for i, chunk in enumerate((runtime[:CUT], runtime[CUT:]))
        ]
        modules = []
        for i, name in enumerate(MODULES):
            obj = arts[name]
            key = "evidence" if name == "NativeEvidence" else name
            modules.append(
                self.deploy_one(
                    name,
                    key,
                    raw(obj["bytecode"]["object"]),
                    SENDER,
                    i + 2,
                    raw(obj["deployedBytecode"]["object"]),
                )
            )
        check(
            keccak(
                b"".join(
                    keccak(raw(rpc("eth_getCode", hx(addr), "latest")))
                    for addr in modules
                )
            ).hex()
            == MODULE_PIN,
            "module digest",
        )
        self.refusal(assemble(*reversed(pieces)), "0x")
        check(
            self.deploy_one("state-reader", "helper", assemble(*pieces), 0, 0, runtime)
            == FEED,
            "helper",
        )
        start = builder.start
        init = raw(
            calldata(
                self.contract, "constructor", start, hx(FEED), list(map(hx, modules))
            )
        )
        tail = b"".join(a.rjust(32, b"\0") for a in modules)
        base = raw(self.contract["bytecode"]["object"])
        original = original_args(profile)
        other = original_args("z" if profile == "y" else "y")
        ptr = base + (320).to_bytes(32, "big")
        head = ptr + FEED.rjust(32, b"\0")
        check(init == head + tail + original, "different bootstrap preimages")
        bad = hx(keccak(b"BadBootstrap()")[:4])
        self.refusal(head + tail + other, bad)
        self.refusal(ptr + pieces[0].rjust(32, b"\0") + tail + original, bad)
        self.refusal(head + tail[32:] + tail[:32] + original, bad)
        check(self.deploy_one("verifier", "feed", init, 0, 1) == APP, "feed")
        check(
            self.contracts["feed"]["runtimeHash"] == RUNTIME[profile] != clock.runtime
            and [self.call(k)[12:] for k in GETTERS] == modules
            and self.call("bootstrap") == self.pin
            and self.latest()[1] == start[2]
            and self.latest()[5] == 0
            and self.call("openings")[12:] == FEED
            and self.call("network") == start[-1][0]
            and all(self.call("schedule", i) == s for i, s in enumerate(start[4])),
            "deployment",
        )
        check(
            self.origin(meter.FIRST) == (start[2], 0, 0)
            and self.call("authorized", meter.FIRST) == start[-1][11],
            "genesis authority",
        )
        print("setup checked", profile, self.contracts["feed"], flush=True)


def run(profile, name):
    _, original = reference(profile)
    pin = Pin(original["slot"], original["tipSha256"], profile=profile)
    work = WORK / name
    check(work.resolve().parent == WORK and not work.exists(), "fresh output")
    budget(WORK)
    work.mkdir()
    public = FINALITY / ("stock6529" + profile) / "public"
    with patch.object(baseline, "Feed", Feed):
        trial = baseline.run(
            work, public, pin, WORK / profile.upper(), original["days"]
        )
    baseline.record(work, trial)
    budget(WORK)


if __name__ == "__main__":
    run(*sys.argv[1:])
