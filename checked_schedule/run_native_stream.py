"""Observe a local archive of signed synthetic blocks without a node or wallet.

Supply an independently pinned LIVE.json that includes daysSha256. A complete
input tip.json selects one branch. Only the driver can advance finality.
Stable mode publishes a finalized prefix with a separate tentative directory.
Compact mode includes selected descendants and their state openings as witnesses.
Use a distinct output for each mode. To stop following, create OUTPUT/STOP.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import run_native_evidence as evidence
from . import run_native_history as history

SOURCE = Path(__file__).with_name("native_stream.rs")
COMPACT = SOURCE.parents[1] / "tools/r19/compact_input.rs"
NAME = "native_stream"
MODES = ("stable", "compact")


def install_reader(client):
    """Use the unmodified reader sources from this checkout in a temporary archive."""
    package = client / "crates" / NAME
    package.mkdir()
    # Each standalone reader declares mod native_history. When they are both
    # nested under this binary the two child modules share one implementation.
    shared = b"pub(crate) use crate::native_history::*;\n"
    files = {
        "Cargo.toml": evidence.MANIFEST.replace(evidence.NAME, NAME).encode(),
        "src/main.rs": SOURCE.read_bytes(),
        "src/native_history.rs": history.SOURCE.read_bytes(),
        "src/native_evidence.rs": evidence.SOURCE.read_bytes(),
        "src/compact_input.rs": COMPACT.read_bytes(),
        "src/native_evidence/native_history.rs": shared,
        "src/compact_input/native_history.rs": shared,
    }
    digest = sha256()
    for name, data in files.items():
        path = package / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    entry = evidence.LOCK_ENTRY.replace(evidence.NAME, NAME).encode()
    with (client / "Cargo.lock").open("ab") as lock:
        lock.write(entry)
    digest.update(entry)
    return NAME, NAME, digest.hexdigest()


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="Local repository with the pinned Validator commit")
    parser.add_argument("work", type=Path, help="Separate private directory for the offline build")
    parser.add_argument("input", type=Path, help="Local archive with genesis/, days/, blocks/ and tip.json")
    parser.add_argument("pin", type=Path, help="Trusted LIVE.json")
    parser.add_argument("output", type=Path, help="Exclusive output, new or resumed in the same mode")
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("--slot-ms", type=int, default=300000, choices=(300000, 30000))
    parser.add_argument("--pin-sha256", help="Expected SHA-256 of the exact LIVE.json bytes")
    parser.add_argument("--once", action="store_true", help="Check one frozen tip and exit")
    return parser


def run(args):
    source = args.input.resolve(strict=True)
    output, work = args.output.resolve(), args.work.resolve()
    validator = args.validator.resolve(strict=True)
    if args.mode not in MODES or type(args.slot_ms) is not int or args.slot_ms not in (30000, 300000):
        raise ValueError("Invalid observer mode or clock")
    for a, b in ((source, output), (source, work), (work, output), (validator, output), (validator, work)):
        if a.is_relative_to(b) or b.is_relative_to(a):
            raise ValueError("Use separate input, output, Validator and work directories")
    raw = args.pin.read_bytes()
    digest = sha256(raw).hexdigest()
    if args.pin_sha256 is not None and digest != history.checksum(args.pin_sha256):
        raise ValueError("Live pin digest mismatch")
    pin = json.loads(raw)
    for field in ("genesisRoot", "releaseSha256", "daysSha256"):
        history.checksum(pin.get(field))
    if "slotMs" in pin and (type(pin["slotMs"]) is not int or pin["slotMs"] != args.slot_ms):
        raise ValueError("Clock differs from pin")
    if pin.get("tdhFromSlot") is not None and (type(pin["tdhFromSlot"]) is not int or pin["tdhFromSlot"] != 0):
        raise ValueError("The stream checks all synthetic TDH days")
    exe, sources = history.build(validator, work, install_reader, slot_ms=args.slot_ms)
    revision = history.STOCK_VALIDATOR if args.slot_ms == 30000 else history.VALIDATOR
    print(json.dumps({"validator": revision, "sourceSha256": sources, "binarySha256": sha256(exe.read_bytes()).hexdigest(),
                      "pinSha256": digest, "mode": args.mode, "slotMs": args.slot_ms}), file=sys.stderr, flush=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Use the very same pin checked before the offline build, even on a long run.
    with TemporaryDirectory(dir=work) as temp:
        frozen = Path(temp) / "LIVE.json"
        frozen.write_bytes(raw)
        command = [exe, "--slot-ms", str(args.slot_ms), "--mode", args.mode, source, frozen, output]
        if args.once:
            command.append("--once")
        subprocess.run(command, check=True, stdin=subprocess.DEVNULL)


if __name__ == "__main__":
    run(arguments().parse_args())
