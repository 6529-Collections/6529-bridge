"""Compile the optional one-action forwarder. Use the existing receiver artifact as-is."""

import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.shs_cost import hx

MAIN = "research/r20_action39_bound/BoundRecord.sol"
SOURCE = "d22d01289b80b17168f6e58acd9f679661d8dfd61ee95fcc2351795e4be5cd0c"
CREATION = "1ccd400fd4a2d9dd84a24e22b08f0024d21727ac6ecf42d139bf26cad93d7419"
RUNTIME = "0xa0c6d3ec7b339dd0096790c22bbf4fa958726700b6c179acc914c36e67a9b817"


def compile_forwarder():
    paths = (
        MAIN,
        "research/r20/RecordReceiver.sol",
        "research/r20/RecordPolicy.sol",
        "research/r20/FinalizedArchive.sol",
        "src/r19/StateProof.sol",
        "test/r19/state/IStateBridge.sol",
    )
    sources = {
        name: {"content": Path(name).read_text(encoding="utf8")} for name in paths
    }
    settings = {
        "optimizer": {"enabled": True, "runs": 200},
        "viaIR": True,
        "evmVersion": "prague",
        "metadata": {"bytecodeHash": "none"},
        "outputSelection": {
            MAIN: {
                "BoundRecord": [
                    "abi",
                    "evm.bytecode.object",
                    "evm.deployedBytecode.object",
                    "storageLayout",
                ]
            }
        },
    }
    solc = (
        Path(os.environ["APPDATA"]) / "svm/0.8.37/solc-0.8.37"
        if os.name == "nt"
        else "solc"
    )
    request = {"language": "Solidity", "sources": sources, "settings": settings}
    result = json.loads(
        subprocess.run(
            [solc, "--standard-json"],
            input=json.dumps(request).encode(),
            capture_output=True,
            check=True,
            timeout=60,
        ).stdout
    )
    errors = [
        r["formattedMessage"]
        for r in result.get("errors", [])
        if r["severity"] == "error"
    ]
    check(not errors, "\n".join(errors))
    app = result["contracts"][MAIN]["BoundRecord"]
    creation = bytes.fromhex(app["evm"]["bytecode"]["object"])
    runtime = bytes.fromhex(app["evm"]["deployedBytecode"]["object"])
    check(not app["storageLayout"]["storage"], "unexpected storage")
    return {"abi": app["abi"], "bytecode": {"object": hx(creation)}}, {
        "source": sha256(sources[MAIN]["content"].encode()).hexdigest(),
        "creation": sha256(creation).hexdigest(),
        "runtime": hx(keccak(runtime)),
        "initBytes": len(creation),
        "runtimeBytes": len(runtime),
    }


def pinned():
    artifact, build = compile_forwarder()
    check(
        (build["source"], build["creation"], build["runtime"])
        == (SOURCE, CREATION, RUNTIME),
        "unexpected forwarder",
    )
    return artifact, build
