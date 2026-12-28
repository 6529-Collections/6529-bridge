"""Replay one synthetic signed history using an isolated, pinned Validator archive.

The input directory must contain genesis/, days/<day>.bin and blocks/<height>.bin.
The JSON pin supplies the devnet name, genesisRoot, releaseSha256, height and head.
Supply historySha256 in the pin or --history-sha256 from an independent extraction.
The optional finalizedHeight, finalizedRoot, finalizedEpoch and recordSha256 refer
to the realized checkpoint at the head. Keep inputs, work and outputs private.
Use --slot-ms 30000 for the separate 30-second synthetic profile. The default
uses 300000 protocol milliseconds. Wall-clock acceleration is independent.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

VALIDATOR = "4a1921b44b1923706c4a0ebec6cb48c298b2751a"
STOCK_VALIDATOR = "756669ad3bce2bfc89af45da0f9fca295fac6674"
SOURCE = Path(__file__).with_name("native_history.rs")


def checksum(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:0x)?[a-fA-F0-9]{64}", value):
        raise ValueError("Expected a 32-byte history SHA-256 in hex")
    return value.removeprefix("0x").lower()


def history(blocks, pin, expected):
    height = pin["height"]
    if type(height) is not int or height <= 0:
        raise ValueError("Expected a positive integer height")
    pinned = checksum(pin["historySha256"] if "historySha256" in pin else expected)
    if expected is not None and pinned != checksum(expected):
        raise ValueError("Conflicting history checksums")
    digest = sha256()
    size = 0
    for height in range(1, height + 1):
        data = (blocks / f"{height}.bin").read_bytes()
        if not data:
            raise ValueError(f"Empty block at height {height}")
        size += len(data)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    if digest.hexdigest() != pinned:
        raise ValueError("Block history differs from pin")
    return pinned, size


def install_reader(client):
    # A binary target avoids the test-chain features of dev dependencies.
    bins = client / "crates/chain-node/src/bin"
    bins.mkdir(exist_ok=True)
    source = SOURCE.read_bytes()
    with (bins / "native_history.rs").open("xb") as f:
        f.write(source)
    return "chain-node", "native_history", sha256(source).hexdigest()


def build(validator, work, install=install_reader, *, slot_ms=300000):
    if slot_ms not in (30000, 300000):
        raise ValueError("Unexpected protocol slot length")
    revision = STOCK_VALIDATOR if slot_ms == 30000 else VALIDATOR
    return build_pinned(validator, work, install, revision)


def build_pinned(validator, work, install, revision):
    """Build one of the two archived readers independently of its run-time clock."""
    if revision not in (VALIDATOR, STOCK_VALIDATOR):
        raise ValueError("Unrecognized Validator revision")
    target = work / "target"
    work.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=work) as temp:
        root = Path(temp)
        archive, client = root / "validator.tar", root / "validator"
        env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0",
                   GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", CARGO_NET_OFFLINE="true",
                   CARGO_TARGET_DIR=str(target), CARGO_INCREMENTAL="0", RUSTUP_AUTO_INSTALL="0",
                   TEMP=temp, TMP=temp, TMPDIR=temp)
        subprocess.run(["git", "archive", "--format=tar", f"--output={archive}", revision],
                       cwd=validator, env=env, stdin=subprocess.DEVNULL, check=True)
        with tarfile.open(archive) as files:
            files.extractall(client, filter="data")
        package, name, source_hash = install(client)
        subprocess.run(["cargo", "+1.96.0", "build", "--locked", "--offline", "--release",
                        "-j", "2", "-p", package, "--bin", name],
                       cwd=client, env=env, stdin=subprocess.DEVNULL, check=True)
    exe = target / "release" / (name + (".exe" if os.name == "nt" else ""))
    return exe, source_hash


def run(args, *, install=install_reader, profile=False):
    output = args.output.resolve()
    if output.exists():
        raise ValueError("Use a fresh output directory")
    source = args.input.resolve(strict=True)
    pin_bytes = args.pin.read_bytes()
    pin = json.loads(pin_bytes)
    slot_ms = getattr(args, "slot_ms", 300000)
    if type(slot_ms) is not int or slot_ms not in (30000, 300000):
        raise ValueError("Unexpected protocol slot length")
    if "slotMs" in pin and (type(pin["slotMs"]) is not int or pin["slotMs"] != slot_ms):
        raise ValueError("Protocol slot length differs from pin")
    stock = slot_ms == 30000
    if profile:
        if args.history_sha256 is not None:
            raise ValueError("A genesis profile does not check a block history")
        pin = {k: pin[k] for k in ("name", "genesisRoot", "releaseSha256")}
        evidence = {"profileOnly": True}
    else:
        if stock and (type(pin.get("height")) is not int or not 1 <= pin["height"] < 18 * 2880):
            raise ValueError("Height outside the 18-day synthetic profile")
        digest, size = history(source / "blocks", pin, args.history_sha256)
        # Send the checked digest to the native reader. It hashes the precise
        # block bytes it processes, even if a file changed during compilation.
        pin["historySha256"] = digest
        evidence = {"height": pin["height"], "sha256U64BeLengthAndBlock": "0x" + digest, "bytes": size}
    selection = {"slot_ms": slot_ms} if stock else {}
    exe, source_hash = build(args.validator.resolve(strict=True), args.work.resolve(), install, **selection)
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        dest = Path(temp) / "checked"
        pinned = Path(temp) / "pin.json"
        pinned.write_text(json.dumps(pin), encoding="utf-8")
        mode = ["--profile"] if profile else []
        if stock:
            mode[:0] = ["--slot-ms", "30000"]
            evidence["slotMs"] = slot_ms
        subprocess.run([exe, *mode, source, pinned, dest], stdin=subprocess.DEVNULL, check=True)
        metadata = {"validator": STOCK_VALIDATOR if stock else VALIDATOR, "sourceSha256": source_hash,
                    "binarySha256": sha256(exe.read_bytes()).hexdigest(),
                    "pinSha256": sha256(pin_bytes).hexdigest(), **evidence}
        (dest / "reproduction.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        dest.rename(output)


def arguments(description, *, clock=False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("validator", type=Path, help="Local repository containing the pinned commit")
    parser.add_argument("work", type=Path, help="Private work directory for this build")
    parser.add_argument("input", type=Path)
    parser.add_argument("pin", type=Path)
    parser.add_argument("output", type=Path, help="New directory for checkpoint records and vote counts")
    parser.add_argument("--history-sha256", help="SHA-256 over each big-endian u64 length followed by block bytes")
    if clock:
        parser.add_argument("--slot-ms", type=int, choices=(300000, 30000), default=300000,
                            help="Protocol slot length for the pinned 18-rule devnet, default 300000")
    return parser


if __name__ == "__main__":
    run(arguments(__doc__, clock=True).parse_args())
