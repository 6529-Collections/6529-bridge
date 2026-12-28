"""Replay the frozen signed V26 inputs under V27. Only disposable local chain calls."""

import json
import sys
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

import rlp
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_fast64.build import dependencies
from research.r20_fast64.compare import observed
from research.r20_medium.__main__ import BLOCKS, CLOSED
from research.r20_native import turn
from research.r20_turn64 import source
from research.r20_turn64.__main__ import save
from tools.r19 import shs_cost as harness
from tools.r19.daily_cost import hx
from tools.r19.sepolia import calldata, raw

from .build import BASE, MODULES, PIN, WORK, artpath, load, reserve

REF = {
    "full-16": "fc4fed16eb3108781c5a79c85f34b6489ea5c5c33178f720218624b642ad2baa",
    "full-8": "e88d4d46355c1d262f8a78958d1d69ce6f489fb4554b8dcdd2403c974dda12e4",
    "reuse-16": "6578d135995b60340f74bd9f158520fcd4a4208ccab5297786b088bff1241219",
    "reuse-8": "39592fc7395cd73b6e6c20af4e66869e372b4f75026f20123bac8186f98b350f",
    "turn": "718d73d71477b9798568a9690051002db4b72097768272de2739cfcd96cce57f",
}
ADAPTERS = {
    "r20_medium": "0958329bd0ebddbb53520abfc00dc47bc7495261548122eee05c11b8f6973595",
    "r20_turn64": "82de7a48b6a498b95a20147458d38da2727cafd50d539392d0a79bad5f5a5f38",
}
NAME = "R20Medium"


def pages(rows):
    seen = set()
    for day in sorted(rows):
        entries = rows[day]
        for i in range(0, len(entries), 32):
            data = b"".join(
                kid + acc + bytes(16) + affine[:48] + bytes(16) + affine[48:]
                for acc, _, _, kid, _, affine, _ in entries[i : i + 32]
            )
            if data not in seen:
                yield data
                seen.add(data)


def adapters(work, version):
    dependencies()
    loaded = []
    for module, digest in ADAPTERS.items():
        code = load(BASE / (module + "_v26.py"), digest).decode()
        if version == 27:
            code = code.replace("[-1] == 26", "[-1] == 27").replace(
                "            26,", "            27,"
            )
            code = code.replace("r20_medium._v26", "r20_medium._v27")
            code = code.replace("lab.receipts[4:]", "lab.receipts[s.base['count']:]")
        path = work / (module + ".py")
        path.write_text(code, newline="\n")
        name = f"research.{module}._v{version}"
        spec = spec_from_file_location(name, path)
        test = module_from_spec(spec)
        sys.modules[name] = test
        spec.loader.exec_module(test)
        loaded.append(test)
    return loaded


def delivery(work, version, rows):
    class Lab(harness.Lab):
        def push(self, name, method, *args, **kwargs):
            start = method == "constructor" and name == NAME and version == 27
            if start:
                for k in MODULES[3:]:
                    self.push(k, "constructor")
                bad = calldata(
                    json.loads(artpath(self.out, NAME).read_bytes()),
                    "constructor",
                    *args[:-1],
                    args[-2],
                )
                self.refuse_init(bad)
            answer, logs = super().push(name, method, *args, **kwargs)
            record = self.receipts[-1]
            rpc = self.rpc
            tx = rpc("eth_getTransactionByHash", record["tx"])
            data = raw(tx["input"])
            height = record["number"]
            check(
                tx["value"] == "0x0"
                and int(tx["gas"], 16) == 16000000
                and len(data) <= 125000,
                "different limits",
            )
            path = f"{height}.bin"
            with (work / path).open("xb") as f:
                f.write(data)
            fields = [
                (raw(log["address"]), [raw(k) for k in log["topics"]], raw(log["data"]))
                for log in logs
            ]
            block = rpc("eth_getBlockByNumber", hex(height), False)
            out = (
                keccak(record["refused"].encode())[:4] if record["refused"] else answer
            )
            record.update(
                returnHash=hx(keccak(out)),
                logsHash=hx(keccak(rlp.encode(fields))),
                timestamp=int(block["timestamp"], 16),
                nonce=int(tx["nonce"], 16),
                to=tx["to"],
                sha256=sha256(data).hexdigest(),
                dataFile=path,
            )
            if start:
                check(self.call(NAME, "bootstrap") == args[0], "wrong bootstrap")
                before = self.call(NAME, "latest")
                self.refuse_call("MissingPage()", "install", 20746, rows[20746])
                self.refuse_call("BadRoster()", "stage", b"x")
                page_count = 0
                for i, payload in enumerate(pages(rows)):
                    result, _ = self.push(
                        NAME, "stage", payload, seat=1 + i % 2, preview=2 - i % 2
                    )
                    check(
                        raw(rpc("eth_getCode", hx(result[-20:]), "latest"))
                        == b"\0" + payload,
                        "page bytes",
                    )
                    self.refuse_call("AlreadyInstalled()", "stage", payload)
                    if i == 0 and len(rows[20746]) > 32:
                        self.refuse_call("MissingPage()", "install", 20746, rows[20746])
                    page_count += 1
                check(self.call(NAME, "latest") == before, "cache changed state")
                print("pages", page_count, flush=True)
            return answer, logs

        def refuse_call(self, error, method, *args):
            data = calldata(self.artifacts[NAME], method, *args)
            self.refuse_init(data, error, self.addresses[NAME])

        def refuse_init(self, data, error="BadBootstrap()", to=None):
            tx = {"from": self.users[0], "data": data, "gas": hex(16_000_000)}
            if to:
                tx["to"] = to
            check(
                self.rpc(
                    "eth_call",
                    tx,
                    "latest",
                    expected_error=hx(keccak(error.encode())[:4]),
                ),
                "unexpected acceptance",
            )

    return Lab


def artifact(out, source, name):
    check(source == name, "artifact")
    return json.loads(artpath(out, name).read_bytes())


def differential(before, after, frames, version):
    calls = [
        r
        for r in after["receipts"]
        if not r["contract"] and r["action"] != NAME + ".stage"
    ]
    for a, b in zip(before["receipts"][4:], calls, strict=True):
        for k in (
            "action",
            "seat",
            "preview",
            "refused",
            "accepted",
            "size",
            "calldata",
        ):
            check(a[k] == b[k], "changed " + k)
        if version == 26:
            check(a["gas"] == b["gas"], "V26 gas drift")
    for a, b in zip(before["history"], after["history"], strict=True):
        slot = a["slot"]
        check(
            a["observed"] == observed(frames[slot - 1], frames[slot + 15], 26)
            and b["observed"] == observed(frames[slot - 1], frames[slot + 15], version)
            and dict(a, observed=b["observed"]) == b,
            "changed signed outcome",
        )
    check(
        len(after["history"]) == 23
        and before.get("eligibility") == after.get("eligibility"),
        "eligibility",
    )
    check(
        before["runtime"]["R20Proofs"] == after["runtime"]["R20Proofs"], "opened source"
    )
    if version == 26:
        check(before["runtime"] == after["runtime"], "runtime drift")


def run(work, public, kind, build, version):
    reserve()
    check(
        work.resolve().parent == WORK and not work.exists(), "fresh working directory"
    )
    load(BASE / "summary.json", PIN)
    before = json.loads(load(BASE / (kind + "-26.json"), REF[kind]))
    small = kind == "turn"
    if small:
        loaded = turn.load(public, turn.PROFILE, CLOSED, BLOCKS, turn.PIN)
        rows, frames = loaded[3], loaded[4]
    else:
        loaded = source.load(public)
        rows, frames = loaded.rows, loaded.frames
    work.mkdir()
    medium, wide = adapters(work, version)
    lab = delivery(work, version, rows)
    out = build / "work/foundry-out"
    for module in (medium, wide):
        module.Lab = lab
    with patch.object(harness, "artifact", artifact):
        if small:
            result = medium.replay(loaded, out)
        else:
            result = wide.run(
                loaded, out, kind.startswith("reuse"), int(kind.split("-")[1])
            )
    differential(before, result, frames, version)
    for r in result["receipts"]:
        del r["simulationMs"], r["inclusionMs"]
    result.update(profile=kind, version=version, sourceSha256=REF[kind])
    digest = save(work / "run.json", result)
    print("saved", len(result["receipts"]), digest)
    for action, cost in result["charges"].items():
        print(action, cost)
    reserve()


if __name__ == "__main__":
    directory, public, kind, build = sys.argv[1:]
    v = 26 if build == "v26" else 27
    path = (
        (BASE / ("turn-v26" if kind == "turn" else "fast"))
        if v == 26
        else (WORK / build)
    )
    run(WORK / directory, Path(public), kind, path, v)
