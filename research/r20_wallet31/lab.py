"""Replay an independently sealed historical export in a fresh loopback EVM."""

import json
import os
import subprocess
import time
from hashlib import sha256
from pathlib import Path

from eth_abi import encode

from reader.codec import check
from research.r20_large_meter.evidence import read
from research.r20_resume.archive import CONTROLLER, payload
from research.r20_resume.host import code, mine
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import hx, raw

WITNESS = "795cdc3df9bffdbd5491d0517d0d39c656d243aa738e9614956e47861269c582"
RUN = "a48c70cb6bc62003f9190b6c2bf7fb5c852d3eb5a7c4f01e157ef16c91ebaa64"
START = 1792454400


def load(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest, "input pin")
    return json.loads(data)


def build(w):
    main = "research/r20_wallet31/ExportView.sol"
    sources = {
        p: {"content": Path(p).read_text(encoding="utf8")}
        for p in (
            main,
            "src/Outbox.sol",
            "src/StateV2.sol",
            "src/r19/StateProof.sol",
            "test/r19/state/IStateBridge.sol",
            "research/r20/FinalizedArchive.sol",
        )
    }
    settings = {
        "optimizer": {"enabled": True, "runs": 200},
        "viaIR": True,
        "evmVersion": "prague",
        "metadata": {"bytecodeHash": "none"},
        "outputSelection": {
            main: {
                "ExportView": ["abi", "evm.bytecode.object", "evm.methodIdentifiers"]
            }
        },
    }
    solc = (
        Path(os.environ["APPDATA"]) / "svm/0.8.37/solc-0.8.37"
        if os.name == "nt"
        else "solc"
    )
    request = {"language": "Solidity", "sources": sources, "settings": settings}
    process = subprocess.run(
        [solc, "--standard-json"],
        input=json.dumps(request).encode(),
        capture_output=True,
        timeout=120,
        check=True,
    )
    result = json.loads(process.stdout)
    errors = [
        r["formattedMessage"]
        for r in result.get("errors", [])
        if r["severity"] == "error"
    ]
    check(not errors, "\n".join(errors))
    ctr = result["contracts"][main]["ExportView"]
    check(
        "0x" + ctr["evm"]["methodIdentifiers"][w["signature"]] == w["selector"],
        "signature",
    )
    return {
        "abi": ctr["abi"],
        "bytecode": {"object": "0x" + ctr["evm"]["bytecode"]["object"]},
    }


def send(rpc, dst, data, seat=0, ok=True):
    actor = rpc("eth_accounts")[seat]
    tx = {"value": "0x0", "data": data, "gas": hex(16_000_000), "from": actor}
    if dst:
        tx["to"] = dst
    txid = rpc("eth_sendTransaction", tx)
    for _ in range(100):
        receipt = rpc("eth_getTransactionReceipt", txid)
        if receipt is not None:
            break
        time.sleep(0.02)
    check(receipt and int(receipt["status"], 16) == int(ok), "unexpected disposition")
    mined = rpc("eth_getTransactionByHash", txid)
    check(
        mined["input"] == data
        and mined["from"] == actor
        and mined["to"] == dst
        and mined["value"] == "0x0"
        and mined["blockHash"] == receipt["blockHash"]
        and receipt["transactionHash"] == txid,
        "wrong call",
    )
    return receipt


def setup(rpc, folder, run, w, ctr):
    check(
        rpc("eth_chainId") == hex(w["chainId"]) == hex(31337)
        and w["archive"] == CONTROLLER
        and w["version"] == 31,
        "context",
    )
    for row in run["receipts"][:-2]:
        mine(rpc, row, payload(folder, row))
    check(code(rpc, CONTROLLER, "latest") == w["runtime"], "controller")
    origin = (
        CONTROLLER,
        raw(w["runtime"]),
        raw(w["bootstrap"]),
        raw(w["network"]),
        raw(w["schedule"]),
        31,
    )
    creation = calldata(ctr, "constructor", origin)
    receipt = send(rpc, None, creation)
    address = receipt["contractAddress"]
    print(
        "reader",
        address,
        code(rpc, address, "latest"),
        int(receipt["gasUsed"], 16),
        flush=True,
    )
    return address, receipt


def evidence(w, c, ctr):
    data = raw(c["calldata"])
    check(
        hx(data[:4]) == w["selector"]
        and sha256(data).hexdigest() == c["calldataSha256"],
        "encoding",
    )
    args = read(w["types"], data[4:])
    check(calldata(ctr, "walletAtExport", *args) == c["calldata"], "reencoding")
    value = hx(encode(["(bytes32,uint64,uint64,uint8)"], [args[-1][0]]))
    return args, value


def inputs(folder, doc):
    w = load(doc, WITNESS)
    check(w["runSha256"] == RUN, "archive pin")
    return load(folder / "run.json", RUN), w, build(w)
