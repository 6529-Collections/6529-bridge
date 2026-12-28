"""Regenerate one pinned, synthetic native archive in a new directory."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

from reader.codec import check
from .audit import audit, PINS
from .build import build, STOCK_VALIDATOR


def run(args):
    check(args.synthetic_long6529a is True, "explicit lab flag required")
    output = args.output.resolve()
    check(not args.output.is_symlink() and not output.exists(), "use a fresh output directory")
    ref = args.reference.resolve(strict=True)
    check(ref.is_file() and 0 < ref.stat().st_size <= 128 << 20, "expected a packed public history")
    check(sha256(ref.read_bytes()).hexdigest() == PINS[args.snapshot][0], "wrong archived CE")
    validator = args.validator.resolve(strict=True)
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        temp = Path(scratch)
        binary, sources = build(validator, temp)
        root = temp / "fixture"
        subprocess.run([binary, "--synthetic-long6529a", root, args.snapshot, ref],
                       cwd=temp, stdin=subprocess.DEVNULL, check=True)
        public = root / "public"
        checks = audit(public, args.snapshot)
        provenance = dict(validator=STOCK_VALIDATOR, sourceSha256=sources, audit=checks)
        (public / "reproduction.json").write_bytes((json.dumps(provenance, indent=2) + "\n").encode())
        public.rename(output)
    print(json.dumps(checks, indent=2))


def arguments(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--synthetic-long6529a", action="store_true", required=True)
    ap.add_argument("--validator", type=Path, required=True, help="Local repository with the pinned Validator revision")
    ap.add_argument("--reference", type=Path, required=True, help="Public blocks.bin for the selected snapshot")
    ap.add_argument("--snapshot", choices=PINS, required=True)
    ap.add_argument("--output", type=Path, required=True, help="Fresh output directory")
    return ap.parse_args(argv)


if __name__ == "__main__":
    run(arguments())
