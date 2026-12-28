"""Compile the consumer in isolation with cached Solidity 0.8.37."""

import json
import os
from pathlib import Path
import shutil
import subprocess

from reader.codec import check

SOURCES = ("test/r19/state/StateFacts.sol", "research/shs_quorum/QuorumRead.sol",
           "test/r19/state/IStateBridge.sol", "src/r19/StateProof.sol", "src/r19/WalletTdhReader.sol",
           "src/r19/ICheckpoints.sol", "src/Outbox.sol")
ORIGINAL = Path("../finality/seats04/clean01/reader")
BASE = Path("../finality/small-facts")
LIMIT = 9750


def guard():
    check(shutil.disk_usage(Path.cwd()).free > 19*1024**3, "disk headroom")
    if BASE.is_dir():
        check(sum(p.stat().st_size for p in BASE.rglob("*") if p.is_file()) < 60*1024**2, "output cap")


def compile_local(sources, runs=1):
    guard()
    settings = dict(optimizer=dict(enabled=True, runs=runs), viaIR=True, evmVersion="prague",
                    metadata=dict(bytecodeHash="none"),
                    outputSelection={"*": {"*": ["abi", "evm.bytecode.object", "evm.deployedBytecode.object"]}})
    compiler = Path(os.environ["APPDATA"]) / "svm/0.8.37/solc-0.8.37" if os.name == "nt" else "solc"
    job = dict(language="Solidity", sources={p: dict(content=s) for p, s in sources.items()}, settings=settings)
    run = subprocess.run([compiler, "--standard-json"], input=json.dumps(job).encode(),
                         capture_output=True, timeout=120, check=True)
    result = json.loads(run.stdout)
    errors = [x["formattedMessage"] for x in result.get("errors", []) if x["severity"] == "error"]
    check(not errors, "\n".join(errors))
    return {n: dict(abi=c["abi"], bytecode=dict(object="0x"+c["evm"]["bytecode"]["object"]),
                    deployedBytecode=dict(object="0x"+c["evm"]["deployedBytecode"]["object"]))
            for file in result["contracts"].values() for n, c in file.items()}


def length(artifact):
    return (len(artifact["deployedBytecode"]["object"])-2)//2


def read():
    return {p: Path(p).read_text(encoding="utf8") for p in SOURCES}
