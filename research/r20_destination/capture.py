"""Capture proofs only from an unmodified signed action-c rehearsal on fresh Anvil."""

import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20.local import APP
from research.r20.model import OBS
from research.r20_reuse import deliver, one_call
from research.r20_reuse import outbound as src
from tools.r19.daily_cost import hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab

from .common import header, key, quantity, wire
from .verify import EXPECTED, verify
from .verify import digest as projection

REFERENCES = {
    "pair": (
        "ac-pair02.json",
        "a3f7ec1686809f96f73cf8fb016dd22243a125b19b7a282e43e874eb21314239",
    ),
    "full": (
        "ac-full02.json",
        "926f99d10fcef4d6c3e8678110d39fa949d031bf0283b46356761cdbc7dbd3f7",
    ),
    "one": (
        "ac-one01.json",
        "235442fa1b4384092a29c043faa4a396b8fc089611c8d1de69d3545188f688b0",
    ),
}
MODES = ("direct", "bundle", "full", "single", "ready", "published")
EFFECTS = (APP + ".consume", APP + ".advanceAndConsume", "PairRecord.publish")


def source_name(mode):
    return deliver.full.NAME if mode == "full" else deliver.NAME


def reference(folder, mode):
    group = (
        "full" if mode == "full" else "pair" if mode in ("direct", "bundle") else "one"
    )
    name, digest = REFERENCES[group]
    raw_ref = (folder / name).read_bytes()
    check(sha256(raw_ref).hexdigest() == digest, "wrong reference")
    data = parse(raw_ref)
    check(
        data["event"] == hx(src.EVENT) and data["pin"] == hx(src.PIN), "unknown action"
    )
    ref = data.get("sessions", data.get("runs"))[mode]
    addresses = ref["destination"]["addresses"]

    def contract(name):
        return {"address": addresses[name], "codeHash": ref["runtime"][name]}

    first = min(r["number"] for r in ref["receipts"] if r["action"] in EFFECTS)
    rows = [
        [
            r["number"],
            r["action"],
            r["refused"],
            r["calldata"],
            r["gas"],
            r["sender"],
            addresses[r["action"].split(".")[0]],
        ]
        for r in ref["receipts"]
        if r["number"] >= first - 1
    ]
    check(
        projection(
            digest,
            ref["observations"],
            contract(source_name(mode)),
            contract(APP),
            rows,
        )
        == EXPECTED[mode],
        "wrong independent projection",
    )
    return ref, digest


def layout(lab, name, label):
    (entry,) = [
        x
        for x in lab.artifacts[name]["storageLayout"]["storage"]
        if x["label"] == label
    ]
    check(
        entry["slot"] == "0"
        and entry["offset"] == 0
        and entry["type"] == "t_mapping(t_bytes32,t_bytes32)",
        "unsupported mapping",
    )


def capture(lab, ref, mode, digest):
    rpc = lab.rpc
    archive = source_name(mode)
    layout(lab, archive, "observation")
    layout(lab, APP, "records")
    observations = ref["observations"]
    attempts = [r for r in lab.receipts if r["action"] in EFFECTS]
    (effect,) = [r for r in attempts if r["accepted"]]
    first = attempts[0]["number"]
    end = lab.receipts[-1]["number"]
    before = effect["number"] - 1
    addresses = ref["destination"]["addresses"]
    check(
        addresses == lab.addresses and quantity(rpc("eth_blockNumber")) == end,
        "different chain",
    )
    blocks = []
    txs = []
    for i in range(first - 1, end + 1):
        block = rpc("eth_getBlockByNumber", hex(i), False)
        block["headerRlp"] = wire(block)
        blocks.append(block)
        for tid in block["transactions"]:
            receipt = rpc("eth_getTransactionReceipt", tid)
            (row,) = [r for r in lab.receipts if r["tx"] == tid]
            raw_tx = rpc("eth_getRawTransactionByHash", tid)
            check(hx(keccak(raw(raw_tx))) == tid, "transaction hash")
            txs.append(
                {
                    "raw": raw_tx,
                    "receipt": receipt,
                    "action": row["action"],
                    "refused": row["refused"],
                }
            )
    pin = {
        "chainId": 31337,
        "mode": mode,
        "event": hx(src.EVENT),
        "payload": hx(bytes([1]) * 32),
        "reference": digest,
    }
    code = {}
    for who, name in [("archive", archive), ("receiver", APP)]:
        code[who] = rpc("eth_getCode", addresses[name], hex(end - 2))
        pin[who] = {"address": addresses[name], "codeHash": ref["runtime"][name]}
        check(hx(keccak(raw(code[who]))) == pin[who]["codeHash"], "different runtime")

    def point(n):
        block = blocks[n - (first - 1)]
        out = {"header": header(block)}
        for who, ids in (
            ("archive", [x["source"] for x in observations]),
            ("receiver", [pin["event"]]),
        ):
            slots = list(map(key, ids))
            proof = rpc("eth_getProof", pin[who]["address"], slots, hex(n))
            check(
                [int(x["key"], 16) for x in proof["storageProof"]]
                == [int(x, 16) for x in slots],
                "wrong storage order",
            )
            out[who] = proof
        return out

    evidence = dict(
        mode=mode,
        chainId=31337,
        observations=observations,
        code=code,
        transactions=txs,
        blocks=blocks,
        before=point(before),
        after=point(before + 1),
        expired=point(end),
        **point(end - 2),
    )
    pin["header"] = evidence["header"]
    for when in ("before", "after", "expired"):
        pin[when] = evidence[when]["header"]
    return evidence, pin


def save(path, obj):
    data = json.dumps(obj, indent=2, sort_keys=True).encode() + b"\n"
    check(len(data) < 5_000_000, "large export")
    with path.open("xb") as f:
        f.write(data)
    print(path.name, len(data), sha256(data).hexdigest(), flush=True)


def run(loaded, action, options, mode):
    ref, digest = reference(options.references, mode)
    exported = []

    class CaptureLab(Lab):
        def push(self, name, method, *args, **kwargs):
            result = super().push(name, method, *args, **kwargs)
            if (name, method, kwargs.get("refused")) == (APP, "consume", "NotUsable()"):
                exported.append(capture(self, ref, mode, digest))
            return result

    module = deliver if mode in ("direct", "bundle", "full") else one_call
    with patch.object(module, "Lab", CaptureLab):
        if mode == "full":
            session = deliver.full_session(loaded, action, options)
        elif module == deliver:
            expected = (
                decode([OBS], raw(ref["observations"][0]["abi"]))[0]
                if mode == "bundle"
                else None
            )
            session = deliver.compact_session(loaded, action, options, expected)
        else:
            session = one_call.run(loaded, action, options, mode)
    ((evidence, pin),) = exported
    check(
        session["destination"]["header"] == evidence["header"]
        and session["runtime"] == ref["runtime"]
        and session["observations"] == ref["observations"],
        "different capture",
    )
    for got, want in zip(session["receipts"], ref["receipts"], strict=True):
        check(
            all(
                got[k] == want[k]
                for k in (
                    "action",
                    "accepted",
                    "refused",
                    "calldata",
                    "size",
                    "sender",
                    "gas",
                )
            ),
            "different rehearsal",
        )
    verify(evidence, pin)
    save(options.output / f"{mode}.json", evidence)
    save(options.output / f"{mode}.pin.json", pin)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    for name in ("archive", "artifacts", "readers", "helpers", "references", "output"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--modes", nargs="+", choices=MODES, required=True)
    options = cli.parse_args()
    check(
        len(options.modes) == len(set(options.modes))
        and not any(
            (options.output / (m + s)).exists()
            for m in options.modes
            for s in (".json", ".pin.json")
        ),
        "existing export",
    )
    check(shutil.disk_usage(options.output).free > 19.75 * 2**30, "disk reserve")
    loaded, action = src.load(options.source)
    print("checked action-c", src.CLOSED, flush=True)
    for m in options.modes:
        check(shutil.disk_usage(options.output).free > 19.75 * 2**30, "disk reserve")
        run(loaded, action, options, m)


if __name__ == "__main__":
    main()
