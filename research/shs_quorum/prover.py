"""Compile the pinned experimental verifier independently of the bridge."""

import json
import subprocess
from hashlib import sha256

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.sepolia import raw
from tools.r19.shs_cost import fixed

LIBRARIES = {
    "KeccakChallenger.sol": "c63d2ef2429961782b07579cf4cfc05e73e71a96cefe9735f51065f2a3d0931a",
    "Goldilocks3.sol": "c2b590064c2ed8b4d8b1d944d5ad1e729f2da997e8df6c8ddf654b0d9c90f007",
}
PROFILES = {
    "tiny": (
        "ApplicationGl3Tiny",
        "d206fde251f978db4ddb517b6e0cd5f832a3a1684800c7e26072adc6cfbdfcf1",
        "1afb5283e8d5047012a2d22d04291cb15ab99dff4dd6aacd01013ced347b5110",
        65512,
    ),
    "test": (
        "ApplicationGl3",
        "b9737011df8f8585435b1aa19014023e74ad37c6f7459ec3b818f1370d34e951",
        "d2e6201f85a359533404d46a5c6a6d913f31470c3277c09e60bdfcd67a30cdca",
        108584,
    ),
}
# This data is used only by the independent receipt checker.
WORDS = [
    17000,
    18000,
    19000,
    18500,
    16500,
    17500,
    106500,
    106500,
    0,
    63,
    31,
    59,
    4,
    106500,
    89000,
    87500,
    106500,
]


def prepare(directory, profile, compiler, workspace):
    name, pin, digest, length = PROFILES[profile]
    check(compiler.is_file(), "expected solc 0.8.37")
    proof = raw((directory / profile / "app.wire.hex").read_text().strip())
    check(
        len(proof) == length and keccak(proof).hex() == digest,
        "different archived proof",
    )
    meta = json.loads((directory / profile / "app.meta.json").read_bytes())
    check(
        (
            meta["public_values"],
            meta["field"],
            meta["num_queries"],
            meta["query_pow_bits"],
        )
        == (WORDS, "gl3", 21, 20),
        "wrong public values or parameter profile",
    )
    path = "generated/" + name + ".sol"
    files = {**LIBRARIES, path: pin}
    sources = {
        "src/" + f: {"content": fixed(directory / "sol/src" / f, h).decode()}
        for f, h in files.items()
    }
    output = ["abi", "evm.bytecode.object", "evm.deployedBytecode.object"]
    settings = {
        "evmVersion": "prague",
        "optimizer": {"enabled": True, "runs": 200},
        "outputSelection": {"*": {"*": output}},
    }
    payload = {"language": "Solidity", "sources": sources, "settings": settings}
    run = subprocess.run(
        [str(compiler), "--standard-json"],
        input=json.dumps(payload).encode(),
        stdout=subprocess.PIPE,
        check=True,
        timeout=120,
    )
    result = json.loads(run.stdout)
    check(
        not any(e["severity"] == "error" for e in result.get("errors", ())),
        "solc failed",
    )
    record = result["contracts"]["src/" + path][name]
    check(
        "0.8.37+"
        in subprocess.check_output(
            [str(compiler), "--version"], stdin=subprocess.DEVNULL, timeout=10
        ).decode(),
        "unexpected solc",
    )
    runtime = bytes.fromhex(record["evm"]["deployedBytecode"]["object"])
    init = record["evm"]["bytecode"]["object"]
    check(0 < len(runtime) <= 24576 and len(init) <= 2 * 49152, "program size")
    abi = [
        *record["abi"],
        {"type": "constructor", "inputs": [], "stateMutability": "nonpayable"},
    ]
    folder = workspace / (name + ".sol")
    folder.mkdir()
    (folder / (name + ".json")).write_text(
        json.dumps({"abi": abi, "bytecode": {"object": "0x" + init}})
    )
    return (
        proof,
        name,
        runtime,
        {
            "profile": profile,
            "verifier": name,
            "compilerSha256": sha256(compiler.read_bytes()).hexdigest(),
            "runtimeKeccak": keccak(runtime).hex(),
            "runtimeBytes": len(runtime),
            "sourceSha256": files,
            "proofKeccak": digest,
            "proofBytes": len(proof),
            "words": WORDS,
            "settings": settings,
        },
    )
