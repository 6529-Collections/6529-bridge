"""Build a disposable Validator workspace from one local Git archive. No node process."""
from hashlib import sha256
from pathlib import Path
import os
import subprocess
import tarfile

from checked_schedule.run_native_history import STOCK_VALIDATOR
from reader.codec import check

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MANIFEST = """[package]
name = "long-native"
version = "0.0.1"
edition = "2021"
publish = false

[dependencies]
blst = { version = "=0.3.17", features = ["portable"] }
chain-block = { path = "../chain-block" }
chain-exec = { path = "../chain-exec" }
chain-node = { path = "../chain-node" }
chain-state = { path = "../chain-state" }
chain-tx = { path = "../chain-tx", features = ["test-utils"] }
commit = { path = "../commit" }
keys = { path = "../keys" }
serde_json = "=1.0.157"
serde = { version = "=1.0.230", features = ["derive"] }
sha2 = "=0.10.9"
"""
LOCK = """
[[package]]
name = "long-native"
version = "0.0.1"
dependencies = [
 "blst",
 "chain-block",
 "chain-exec",
 "chain-node",
 "chain-state",
 "chain-tx",
 "commit",
 "keys",
 "serde",
 "serde_json",
 "sha2 0.10.9",
]
"""


def install(client):
    crates = client / "crates"
    package = crates / "long-native"
    package.mkdir()
    src = package / "src"
    src.mkdir()
    # Take the unmodified constructor and its enclosing types. The remaining
    # functions require a node's data directory, which this lab never opens.
    source = (crates / "node-api/src/network.rs").read_bytes()
    cutoff = source.index(b"    /// This chain 1, followed by a chain 2")
    compact = (ROOT / "tools/r19/compact_input.rs").read_bytes()
    evidence = (ROOT / "checked_schedule/native_evidence.rs").read_bytes()
    check(compact.count(b"mod native_history;") == 1, "unexpected compact producer")
    check(evidence.count(b"mod native_history;") == 1, "unexpected evidence producer")
    files = {
        "network.rs": source[:cutoff] + b"}\n",
        "devnet_chain.rs": (crates / "node/src/devnet_chain.rs").read_bytes(),
        "devnet_chain/rule_v3.rs": (crates / "node/src/devnet_chain/rule_v3.rs").read_bytes(),
        "native_history.rs": (ROOT / "checked_schedule/native_history.rs").read_bytes(),
        "evidence.rs": evidence.replace(b"mod native_history;", b"use crate::native_history;"),
        "compact.rs": compact.replace(b"mod native_history;", b"use crate::native_history;"),
        **{p: (HERE / p).read_bytes() for p in ["bootstrap.rs", "main.rs", "generate.rs", "anchor.json"]},
    }
    for name, data in files.items():
        path = src / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
    (package / "Cargo.toml").write_bytes(MANIFEST.encode())
    with (client / "Cargo.lock").open("ab") as handle:
        handle.write(LOCK.encode())
    return {name: sha256(data).hexdigest() for name, data in files.items()}


def build(validator, temp):
    check(STOCK_VALIDATOR == "756669ad3bce2bfc89af45da0f9fca295fac6674", "wrong Validator revision")
    archive = temp / "validator.tar"
    client = temp / "source"
    target = temp / "target"
    env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", CARGO_NET_OFFLINE="true",
               CARGO_TARGET_DIR=str(target), CARGO_INCREMENTAL="0", RUSTUP_AUTO_INSTALL="0",
               TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
    for key in ("GENESIS_SLOT_DIR", "GENESIS_REQUIRED"):
        env.pop(key, None)
    subprocess.run(["git", "archive", "--format=tar", f"--output={archive}", STOCK_VALIDATOR],
                   cwd=validator, env=env, stdin=subprocess.DEVNULL, check=True)
    with tarfile.open(archive) as files:
        files.extractall(client, filter="data")
    sources = install(client)
    subprocess.run(["cargo", "+1.96.0", "build", "--locked", "--offline", "--release",
                    "-j", "2", "-p", "long-native", "--bin", "long-native"],
                   cwd=client, env=env, stdin=subprocess.DEVNULL, check=True)
    binary = target / "release" / ("long-native.exe" if os.name == "nt" else "long-native")
    return binary, sources
