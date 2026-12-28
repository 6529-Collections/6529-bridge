"""Build or launch an independent stock 30s compact observer for delayed links.

This process only reads the local archive and writes a new, disjoint output.
The ordinary native driver selects a branch and checks finality. Tentative
descendants and their openings are witnesses and may be replaced. Readers
must check publication before and after use. To stop, create OUTPUT/STOP.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from checked_schedule import run_native_history as history
from checked_schedule import run_native_stream as stream
from . import __main__ as delayed


def install_reader(client):
    # Preserve the stock streaming reader and the exact parent-key selector
    # from the independently runnable closed-history exporter.
    package, name, original = stream.install_reader(client)
    target = client / "crates" / package / "src/compact_input.rs"
    with TemporaryDirectory(dir=client) as temp:
        _, binary, _ = delayed.install_reader(Path(temp))
        expanded = (Path(temp) / "crates/chain-node/src/bin" / binary / "main.rs").read_bytes()
    target.write_bytes(expanded)
    digest = sha256(bytes.fromhex(original) + len(expanded).to_bytes(8, "big") + expanded)
    return package, name, digest.hexdigest()


def separate(*paths):
    for i, a in enumerate(paths):
        for b in paths[:i]:
            if a.is_relative_to(b) or b.is_relative_to(a):
                raise ValueError("Use disjoint directories")


def build(args):
    validator = args.validator.resolve(strict=True)
    work = args.work.resolve()
    bundle = args.bundle.resolve()
    separate(validator, work, bundle)
    if bundle.exists():
        raise ValueError("Use a new observer bundle")
    if history.STOCK_VALIDATOR != delayed.REVISION:
        raise ValueError("Unexpected Validator revision")
    exe, sources = history.build(validator, work, install_reader, slot_ms=30000)
    bundle.mkdir(parents=True)
    copied = Path(shutil.copy2(exe, bundle / exe.name))
    metadata = dict(validator=delayed.REVISION, sourceSha256=sources, executable=copied.name,
                    binarySha256=sha256(copied.read_bytes()).hexdigest(), mode="compact", slotMs=30000)
    (bundle / "build.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metadata))


def run(args):
    bundle = args.bundle.resolve(strict=True)
    source = args.input.resolve(strict=True)
    output = args.output.resolve()
    separate(bundle, source, output)
    if output.exists():
        raise ValueError("Use a new observer output")
    meta = json.loads((bundle / "build.json").read_bytes())
    exe = (bundle / meta["executable"]).resolve(strict=True)
    if (exe.parent != bundle or meta["validator"] != delayed.REVISION or meta["mode"] != "compact"
            or meta["slotMs"] != 30000 or meta["binarySha256"] != history.checksum(args.binary_sha256)
            or sha256(exe.read_bytes()).hexdigest() != meta["binarySha256"]):
        raise ValueError("Unexpected observer binary or profile")
    raw = (source / "LIVE.json").read_bytes()
    if sha256(raw).hexdigest() != history.checksum(args.pin_sha256):
        raise ValueError("Expected the original trusted LIVE.json digest")
    live = json.loads(raw)
    for field in ("genesisRoot", "releaseSha256", "daysSha256"):
        history.checksum(live.get(field))
    if live.get("slotMs", 30000) != 30000 or live.get("tdhFromSlot") not in (None, 0):
        raise ValueError("Expected full 30s replay")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        pin = Path(tmp) / "LIVE.json"
        pin.write_bytes(raw)
        cmd = [exe, "--slot-ms", "30000", "--mode", "compact", source, pin, output]
        if args.once:
            cmd.append("--once")
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choices = parser.add_subparsers(required=True)
    compile_reader = choices.add_parser("build")
    compile_reader.add_argument("validator", type=Path)
    compile_reader.add_argument("work", type=Path)
    compile_reader.add_argument("bundle", type=Path)
    compile_reader.set_defaults(command=build)
    launch = choices.add_parser("run")
    launch.add_argument("bundle", type=Path)
    launch.add_argument("input", type=Path)
    launch.add_argument("output", type=Path)
    launch.add_argument("--binary-sha256", required=True)
    launch.add_argument("--pin-sha256", required=True)
    launch.add_argument("--once", action="store_true")
    launch.set_defaults(command=run)
    args = parser.parse_args()
    args.command(args)


if __name__ == "__main__":
    main()
