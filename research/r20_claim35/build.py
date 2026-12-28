"""Compile the two existing readers offline. Change only the pinned verifier number."""

import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path

from reader.codec import check

EXPORT = "research/r20_wallet31/ExportView.sol"
FACTS = "test/r19/state/StateFacts.sol"
SOURCE_HASH = "f5b8d2e90eadab9d6146261f8bee035f17478149a9575a44b9223311900d0248"


CREATION = {
    "ExportView": "7cd6e096c86b28156a563ad9cb9e363045fdc1ee4011b3c25f25e8fb2d0a6188",
    "StateFacts": "b06eaf12b1eb789e84c6142368d75bc5a44211aae87ee8f28ac25d1674c6bedb",
}


def versioned(source):
    check(sha256(source.encode()).hexdigest() == SOURCE_HASH, "different V31 source")
    old = "o.verifierVersion != 31"
    check(source.count(old) == 1, "expected one constructor pin")
    return source.replace(old, "o.verifierVersion != 35")


def build():
    sources = {
        key: {"content": Path(key).read_text(encoding="utf8")}
        for key in (
            EXPORT,
            FACTS,
            "src/Outbox.sol",
            "src/StateV2.sol",
            "src/r19/StateProof.sol",
            "src/r19/WalletTdhReader.sol",
            "src/r19/ICheckpoints.sol",
            "test/r19/state/IStateBridge.sol",
            "research/r20/FinalizedArchive.sol",
        )
    }
    sources[EXPORT]["content"] = versioned(sources[EXPORT]["content"])
    names = {EXPORT: "ExportView", FACTS: "StateFacts"}
    fields = ["abi", "evm.bytecode.object", "evm.methodIdentifiers"]
    request = {
        "language": "Solidity",
        "sources": sources,
        "settings": {
            "optimizer": {"enabled": True, "runs": 200},
            "viaIR": True,
            "evmVersion": "prague",
            "metadata": {"bytecodeHash": "none"},
            "outputSelection": {k: {v: fields} for k, v in names.items()},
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
    errors = [
        e["formattedMessage"]
        for e in result.get("errors", [])
        if e["severity"] == "error"
    ]
    check(not errors, "\n".join(errors))
    compiled = {}
    for k, v in names.items():
        artifact = result["contracts"][k][v]
        bytecode = artifact["evm"]["bytecode"]["object"]
        check(
            sha256(bytes.fromhex(bytecode)).hexdigest() == CREATION[v], f"{v} creation"
        )
        if k == EXPORT:
            selectors = artifact["evm"]["methodIdentifiers"]
            check(
                [x for sig, x in selectors.items() if sig.startswith("walletAtExport(")]
                == ["47f2d8d8"],
                "wallet ABI",
            )
        compiled[v] = {"abi": artifact["abi"], "bytecode": {"object": "0x" + bytecode}}
    return compiled
