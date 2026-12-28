"""Export synthetic native blocks and vote evidence for an offline Ethereum replay.

The default mode takes the same arguments and history checksum as run_native_history.
It adds profile.json, rosters.json and one <height>.json per accepted block.
Use --profile with a trusted name, genesisRoot and releaseSha256 to export just
the genesis and schedule data. This mode never opens days/ or blocks/. Neither
mode signs anything or connects to a running Validator.
Select the separate 30-second synthetic profile with --slot-ms 30000.
"""

from hashlib import sha256
from pathlib import Path

if __package__:
    from . import run_native_history as history
else:
    import run_native_history as history

SOURCE = Path(__file__).with_name("native_evidence.rs")
NAME = "native_evidence"

# A private workspace member can use the same portable blst as the Validator
# to serialize its checked signatures. No dependency pins or features change.
MANIFEST = f"""[package]
name = "{NAME}"
version = "0.0.0"
edition = "2021"
publish = false

[features]
test-chain = ["chain-node/test-chain"]

[dependencies]
blst = {{ version = "=0.3.17", features = ["portable"] }}
chain-block = {{ path = "../chain-block" }}
chain-exec = {{ path = "../chain-exec" }}
chain-node = {{ path = "../chain-node" }}
chain-state = {{ path = "../chain-state" }}
chain-tx = {{ path = "../chain-tx" }}
commit = {{ path = "../commit" }}
serde_json = "=1.0.157"
sha2 = "=0.10.9"
"""
LOCK_ENTRY = f"""
[[package]]
name = "{NAME}"
version = "0.0.0"
dependencies = [
 "blst",
 "chain-block",
 "chain-exec",
 "chain-node",
 "chain-state",
 "chain-tx",
 "commit",
 "serde_json",
 "sha2 0.10.9",
]
"""


def install_reader(client):
    package = client / "crates" / NAME
    package.mkdir()
    (package / "src").mkdir()
    files = {"Cargo.toml": MANIFEST.encode(), "src/main.rs": SOURCE.read_bytes(),
             "src/native_history.rs": history.SOURCE.read_bytes()}
    digest = sha256()
    for name, data in files.items():
        (package / name).write_bytes(data)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    with (client / "Cargo.lock").open("ab") as lock:
        lock.write(LOCK_ENTRY.encode())
    digest.update(LOCK_ENTRY.encode())
    return NAME, NAME, digest.hexdigest()


def run(args):
    history.run(args, install=install_reader, profile=args.profile)


if __name__ == "__main__":
    parser = history.arguments(__doc__, clock=True)
    parser.add_argument("--profile", action="store_true", help="Read only the pinned genesis and release schedule")
    run(parser.parse_args())
