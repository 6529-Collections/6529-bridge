"""Build and optionally check raw finalized record exports from six-key synthetic trials.

PUBLIC.json contains network_id and keys, six objects with key_id and pubkey.
All three fields are 0x hex, respectively 32, 32 and 48 bytes. Pin the block
network separately from the daily network. Only a proposal signature is checked.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

CANDIDATE = "c11947b582b7626466d4e1b94cc23483ed28ecf3"
NAME = "finalized_proposal"

# A private member of the disposable archive's crates/* workspace. All
# dependencies already exist at these versions in the candidate lock.
MANIFEST = f"""[package]
name = "{NAME}"
version = "0.0.0"
edition = "2021"
publish = false

[dependencies]
blst = {{ version = "=0.3.17", features = ["portable"] }}
chain-block = {{ path = "../chain-block" }}
chain-node = {{ path = "../chain-node" }}
chain-tx = {{ path = "../chain-tx" }}
keys = {{ path = "../keys" }}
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
 "chain-node",
 "chain-tx",
 "keys",
 "serde_json",
 "sha2 0.10.9",
]
"""


def build(validator, output):
    """Add a reader in a fresh archive without changing any dependency pins."""
    output = output.resolve()
    output.mkdir(exist_ok=True, parents=True)
    target = output / "target"
    env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", CARGO_NET_OFFLINE="true",
               CARGO_PROFILE_DEV_DEBUG="0", CARGO_INCREMENTAL="0", CARGO_TARGET_DIR=str(target),
               CHECKED_VALIDATOR_COMMIT=CANDIDATE)
    env.pop("GENESIS_SLOT_DIR", None)
    env.pop("GENESIS_REQUIRED", None)
    with tempfile.TemporaryDirectory(dir=output) as scratch:
        root = Path(scratch)
        archive, client = root / "validator.tar", root / "client"
        subprocess.run(["git", "archive", "--format=tar", f"--output={archive}", CANDIDATE],
                       cwd=validator, env=env, stdin=subprocess.DEVNULL, check=True)
        with tarfile.open(archive) as files:
            files.extractall(client, filter="data")
        package = client / "crates" / NAME
        package.mkdir()
        (package / "src").mkdir()
        (package / "Cargo.toml").write_text(MANIFEST, encoding="utf-8")
        with (client / "Cargo.lock").open("ab") as lock:
            lock.write(LOCK_ENTRY.encode())
        source = Path(__file__).with_name(NAME + ".rs")
        (package / "src/main.rs").write_bytes(source.read_bytes())
        subprocess.run(["cargo", "+1.96.0", "build", "--locked", "--offline", "-j", "3",
                        "-p", NAME, "--bin", NAME],
                       cwd=client, env=env, stdin=subprocess.DEVNULL, check=True)
    return target / "debug" / (NAME + (".exe" if os.name == "nt" else ""))


def check_rejections(binary, public, records, output):
    """Exercise negative cases on copies of the verified public exports."""
    with tempfile.TemporaryDirectory(dir=output) as scratch:
        root = Path(scratch)
        supplied = root / "public.json"
        sample = root / "sample.bin"
        original = json.loads(public.read_bytes())
        paths = iter(sorted(p for p in records.iterdir() if p.suffix == ".bin"))
        first = next(paths)
        raw = first.read_bytes()
        points = subprocess.run([binary, public, "--points", first], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, check=True)
        fields = json.loads(points.stdout)
        sizes = {"root": 32, "keyId": 32, "pubkey": 48, "keyPoint": 96,
                 "signature": 96, "signaturePoint": 192}
        if set(fields) != set(sizes) or any(
                not fields[k].startswith("0x") or len(bytes.fromhex(fields[k][2:])) != n for k, n in sizes.items()):
            raise RuntimeError("invalid point export")
        # Record prefix = two u64s and root. Header v1's key ID follows its
        # schema, version, network, rule, slot, height and parent root.
        rows = original["keys"]
        keys = {k["key_id"].lower(): k["pubkey"].lower() for k in rows}
        end = len(raw) - 18 * 32
        if (fields["root"] != "0x" + raw[16:48].hex() or fields["keyId"] != "0x" + raw[136:168].hex()
                or fields["pubkey"] != keys[fields["keyId"]]
                or fields["signature"] != "0x" + raw[end - 96:end].hex()):
            raise RuntimeError("point export does not match the signed record")
        checks = 0

        def reject(reason, data=None, context=None):
            nonlocal checks
            supplied.write_text(json.dumps(original if context is None else context), encoding="utf-8")
            if data is not None:
                sample.write_bytes(data)
            for args in ([[root]] if data is None else [[root], ["--points", sample]]):
                result = subprocess.run([binary, supplied, *args], stdin=subprocess.DEVNULL, capture_output=True)
                if result.returncode != 1 or result.stdout or reason not in result.stderr:
                    raise RuntimeError(f"expected rejection for {reason!r}")
                checks += 1

        reject(b"no .bin records")
        reject(b"invalid finalized record", raw[:-1])
        reject(b"oversized input", raw + bytes(2048))
        other = bytearray.fromhex(original["network_id"][2:])
        other[0] ^= 1
        reject(b"wrong chain network", raw, dict(original, network_id="0x" + other.hex()))
        reject(b"duplicate key ID", raw, dict(original, keys=[rows[0], *rows[:-1]]))
        reject(b"invalid public key or key ID", raw,
               dict(original, keys=[dict(rows[0], key_id=rows[1]["key_id"]), *rows[1:]]))
        # SignedBlockHeader ends with the 96-byte proposal signature.
        # Leave the record's 18 state words unchanged.
        reject(b"invalid proposal signature encoding", raw[:end - 96] + bytes(96) + raw[end:])
        # A validly encoded signature for a different signed block has to
        # fail verification even though both records decode on their own.
        for path in paths:
            second = path.read_bytes()
            if second[16:48] != raw[16:48]:
                sig = second[-18 * 32 - 96:-18 * 32]
                reject(b"proposal signature does not verify", raw[:end - 96] + sig + raw[end:])
                break
        return checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="Local repository containing the pinned Validator commit")
    parser.add_argument("output", type=Path, help="Private scratch and build directory outside that repository")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", nargs=2, type=Path, metavar=("PUBLIC.json", "RECORDS"),
                      help="Verify all raw *.bin records and check rejections on copies")
    mode.add_argument("--points", nargs=2, type=Path, metavar=("PUBLIC.json", "ONE.bin"),
                      help="Export blst public key and signature points after native verification")
    args = parser.parse_args()
    binary = build(args.validator, args.output)
    if args.check:
        run = subprocess.run([binary, *args.check], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True)
        summary = json.loads(run.stdout)
        summary["rejectionChecksPassed"] = check_rejections(binary, *args.check, args.output)
        print(json.dumps(summary, sort_keys=True))
    elif args.points:
        public, record = args.points
        subprocess.run([binary, public, "--points", record], stdin=subprocess.DEVNULL, check=True)
    else:
        print(binary)
