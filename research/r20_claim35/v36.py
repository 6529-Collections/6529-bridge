"""Opt-in V36 mirror of the historical read checks. The V35 reader stays pinned."""

import json
import os
import subprocess
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.model import commitment
from research.r20_resume.archive import CONTROLLER, payload
from research.r20_resume.host import code, mine
from research.r20_wallet31.__main__ import ZERO, error, replace
from research.r20_wallet31.lab import START, send
from tools.r19.daily_cost import chain
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import STATE, hx, raw

from .build import EXPORT, SOURCE_HASH, build
from .host import Exercise, stamp
from .native import BOOTSTRAP, CONTROLLER_CODE, N, history, pinned

SUMMARY = "7e90ba47f7ada02a105b56003574ce6a289d82a803fd27b19e5cfef0a5890157"
BUILD = "21d611ad6e7290fba6f4809cb670a32305afc2c92dd33165311b62252242bfdb"
MODULES = "b9c32f77ad7fecdefd057e6d2861424e59dffbc7f270be434b22d4eafa3c5fa2"
PUBLISHED = "0x3831a2c1bef9366ecdf9f7dd3ce5d94dca89db4e07993a578727422ed14869a4"
CREATION = "8dd4fbe43e57a2bb1946392830566b4a30082873ad5ee870dafdb158ec248fb4"


def wallet36():
    """Compile the same V31 source with just the V36 reader pin, in memory."""
    files = (
        EXPORT,
        "src/Outbox.sol",
        "src/StateV2.sol",
        "src/r19/StateProof.sol",
        "test/r19/state/IStateBridge.sol",
        "research/r20/FinalizedArchive.sol",
    )
    sources = {p: {"content": Path(p).read_text(encoding="utf8")} for p in files}
    text = sources[EXPORT]["content"]
    check(sha256(text.encode()).hexdigest() == SOURCE_HASH, "reader source")
    sources[EXPORT]["content"] = text.replace(
        "o.verifierVersion != 31", "o.verifierVersion != 36"
    )
    request = {
        "language": "Solidity",
        "sources": sources,
        "settings": {
            "optimizer": {"enabled": True, "runs": 200},
            "viaIR": True,
            "evmVersion": "prague",
            "metadata": {"bytecodeHash": "none"},
            "outputSelection": {EXPORT: {"ExportView": ["abi", "evm.bytecode.object"]}},
        },
    }
    solc = (
        Path(os.environ["APPDATA"]) / "svm/0.8.37/solc-0.8.37"
        if os.name == "nt"
        else "solc"
    )
    result = json.loads(
        subprocess.run(
            [solc, "--standard-json"],
            input=json.dumps(request).encode(),
            capture_output=True,
            timeout=120,
            check=True,
        ).stdout
    )
    compiled = result["contracts"][EXPORT]["ExportView"]
    creation = bytes.fromhex(compiled["evm"]["bytecode"]["object"])
    check(sha256(creation).hexdigest() == CREATION, "V36 reader creation")
    return {"abi": compiled["abi"], "bytecode": {"object": hx(creation)}}


def replay(trial, folder, case, sizes, o):
    run = json.loads(pinned(folder / "run.json", case["receipts"]))
    rows, rpc = run["receipts"], trial.rpc
    check(
        rpc("eth_chainId") == hex(31337)
        and run["version"] == 36
        and run["stops"] == [8]
        and run["profile"] == folder.name
        and run["publications"] == case["publications"]
        and run["publications"][-1]["commitment"] == PUBLISHED
        and run["publications"][-1]["root"] == hx(o[0][1])
        and len(rows) == case["success"]["count"] + case["refusals"]["count"]
        and rows[13]["contract"] == CONTROLLER
        and run["runtime"]["R20Medium"] == CONTROLLER_CODE,
        "direct V36 case",
    )
    start = perf_counter()
    bindings = []
    for i, row in enumerate(rows):
        if i == len(rows) - 2:
            check(trial.remembered(o) == hx(ZERO), "premature V36 publication")
        receipt = mine(rpc, row, payload(folder, row))
        check(receipt["transactionHash"] == row["tx"], "V36 transaction")
        if i < 14:
            name = row["action"].split(".")[0]
            runtime = code(rpc, row["contract"], "latest")
            check(
                runtime == run["runtime"][name] == "0x" + sizes[name]["runtime"],
                "deployment",
            )
            bindings.append(raw(runtime))
        if i == len(rows) - 2:
            check(
                row["accepted"] and trial.remembered(o) == PUBLISHED,
                "direct V36 publication",
            )
            accepted = trial.storage()
    check(
        keccak(b"".join(bindings[:-1])).hex() == MODULES
        and not rows[-1]["accepted"]
        and trial.storage() == accepted
        and trial.get("bootstrap()") == BOOTSTRAP
        and trial.get("latest()") == hx(encode([STATE], [o[0]])),
        "V36 context",
    )
    return {
        "replayMs": stamp(start),
        "receiptPin": case["receipts"],
        "receipts": len(rows),
        "storage": accepted,
        "number": rows[-2]["number"],
        "publishGas": rows[-2]["gas"],
        "publishBytes": rows[-2]["size"],
        "receiptAgeMs": rows[-2]["timestamp"] * 1000 - trial.s[3],
    }


def read36(trial, ctr, facts, o):
    """Use eth_call only after installing readers on this disposable chain."""
    trial.deploy(generic=True)
    rpc, s = trial.rpc, trial.s
    origin = (CONTROLLER, raw(CONTROLLER_CODE), raw(BOOTSTRAP), s[0], s[16], 36)
    deployment = send(rpc, None, calldata(ctr, "constructor", origin))
    dst = deployment["contractAddress"]
    runtime = code(rpc, dst, "latest")
    check(
        runtime == "0x3e044a417994f88f295a23d9f7e2a121d161233fd94eb464bb73d1086d486c3c",
        "V36 reader runtime",
    )
    ref = rpc("eth_blockNumber")
    block = rpc("eth_getBlockByNumber", ref, False)

    def request(data, refusal=None):
        return rpc(
            "eth_call",
            {"to": dst, "data": data, "gas": hex(16_000_000)},
            ref,
            expected_error=error(refusal) if refusal else None,
        )

    # A matching controller code hash and block root do not substitute for the exact observation.
    args = trial.wallet(0)
    trial.call("older-observation", "walletAtExport", args, refusal="Unavailable")
    trial.call(
        "older-reader", "walletAtExport", replace(args, 0, o), refusal="WrongCheckpoint"
    )
    request(calldata(ctr, "walletAtExport", *args), "Unavailable")
    request(
        calldata(ctr, "walletAtExport", o, s, trial.table.wallets[1], *args[3:]),
        "WrongExport",
    )
    q, _, *tail = trial.latest()
    check(
        request(calldata(ctr, "readLatest", q, o, *tail)) == trial.expected(),
        "V36 latest",
    )
    request(calldata(ctr, "readLatest", replace(q, 3, 1), o, *tail), "Stale")
    keys = [raw(k) for k in facts]
    paths = [raw(item["proof"]) for item in facts.values()]
    result = encode(
        ["bytes[]"],
        [[raw(item["value"]) if item["value"] else b"" for item in facts.values()]],
    )
    check(
        hx(keccak(result))
        == "0x4f65652c104a7674625aa392c5ae815715c9fc9d77dce01b19b4ed5e68ce525d",
        "V35 state record ABI equivalence",
    )
    trial.call("unchanged-38", "values", (o[0][1], keys, paths), hx(result))
    digest, prior = sha256(), sha256()
    timer = perf_counter()
    for i in range(N):
        args = trial.wallet(i)
        old = raw(calldata(trial.artifacts["ExportView"], "walletAtExport", *args))
        new = calldata(ctr, "walletAtExport", o, *args[1:])
        # The only wire change is the twelfth static word of Observation.selected.
        check(
            len(old) == 1956
            and old[356:388] == encode(["uint32"], [35])
            and old[:356] + encode(["uint32"], [36]) + old[388:] == raw(new),
            "wallet calldata",
        )
        value = request(new)
        check(value == trial.expected(i), "V36 wallet")
        prior.update(old + raw(value))
        digest.update(raw(new) + raw(value))
    check(
        prior.hexdigest()
        == "2b436caebcc56c69ea88d063fb85cc930d50e0b9527a111cdb66caf6b34ed618"
        and digest.hexdigest()
        == "cbdb67c94d626374f4b12b79f820037bc9b061a3cd68b28d1666d4adf2e1d6ed"
        and rpc("eth_blockNumber") == ref,
        "V35 equivalence or read block",
    )
    return {
        "wallets": N,
        "readMs": stamp(timer),
        "packetResultSha256": digest.hexdigest(),
        "runtime": runtime,
        "address": dst,
        "readBlock": block["hash"],
        "raw38": hx(keccak(result)),
        "readerGas": int(deployment["gasUsed"], 16),
        "rejected": [
            "older-observation",
            "older-reader",
            "older-call",
            "other-wallet",
            "stale",
        ],
    }


def qualify36(source, root):
    start = perf_counter()
    report = json.loads(pinned(root / "direct1024/summary.json", SUMMARY))
    config = json.loads(pinned(root / "c1024/build.json", BUILD))
    check(
        report["build"] == config
        and config["version"] == 36
        and config["seats"] == N
        and config["modules"] == MODULES
        and "0x" + config["bootstrap"] == BOOTSTRAP
        and report["stops"] == [8]
        and set(report["cases"]) == {"full", "reuse", "release", "seed"},
        "V36 build pins",
    )
    states, facts, exports, source_pins = history(source)
    old, ctr = build(), wallet36()
    check(old["ExportView"]["abi"] == ctr["abi"], "reader ABI")
    out = {
        "scope": "Synthetic direct V36, loopback Prague 31337, reads only after deployment",
        "sourceManifest": source_pins["closed"],
        "nativeRoot": source_pins["root"],
        "v35Reference": source_pins["observation"],
        "observation": PUBLISHED,
        "controller": CONTROLLER,
        "runtime": CONTROLLER_CODE,
        "bootstrap": BOOTSTRAP,
        "modules": MODULES,
        "summary": SUMMARY,
        "build": BUILD,
        "creation": CREATION,
        "cases": {},
    }
    for name, case in report["cases"].items():
        with chain(timestamp=START) as rpc:
            trial = Exercise(rpc, old, states, exports)
            o = replace(trial.o, 0, replace(trial.o[0], 11, 36))
            check(hx(commitment(o)) == PUBLISHED, "V36 observation")
            row = replay(trial, root / "direct1024" / name, case, config["sizes"], o)
            row.update(read36(trial, ctr, facts, o))
            check(row["storage"] == trial.storage(), "read storage")
            out["cases"][name] = row
            print(
                name,
                row["receipts"],
                row["runtime"],
                row["packetResultSha256"],
                flush=True,
            )
    out["wallMs"] = stamp(start)
    return out


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output file")
    output = qualify36(args.source, args.root)
    with args.output.open("x", encoding="utf8") as f:
        json.dump(output, f, indent=2, sort_keys=True)
        f.write("\n")
    print("completed in ms", output["wallMs"])


if __name__ == "__main__":
    main()
