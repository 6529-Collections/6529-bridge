"""Run the public account vectors offline with a preinstalled Rust toolchain and Python dependencies."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "checked_schedule/pq_verify/Cargo.toml"
TOOLCHAIN = "1.96.0"


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path, help="Private Cargo target and scratch directory")
    parser.add_argument("--openssl", default=os.getenv("OPENSSL") or "openssl",
                        help="OpenSSL 3.5 or later, defaults to OPENSSL or PATH")
    parser.add_argument("--reference", type=Path, help="Local pinned leanXMSS reference for the account rehearsal")
    parser.add_argument("--anchor", help="Independently pinned 32-byte daily anchor in hex")
    args = parser.parse_args(argv)
    if (args.reference is None) != (args.anchor is None):
        parser.error("supply --reference and --anchor together")
    if args.reference is not None:
        if not args.reference.is_file():
            parser.error("expected a local reference file")
        if not re.fullmatch(r"(?:0x)?[0-9a-fA-F]{64}", args.anchor):
            parser.error("expected a 32-byte hex anchor")
        args.reference = args.reference.resolve()
    return args


def check_openssl(version):
    match = re.match(r"OpenSSL (\d+)\.(\d+)\.\d+(?:\s|$)", version)
    if not match or tuple(map(int, match.groups())) < (3, 5):
        raise ValueError("select OpenSSL 3.5 or later with --openssl")


def run(args):
    openssl = shutil.which(args.openssl)
    if not openssl:
        raise FileNotFoundError("select a local OpenSSL executable with --openssl")
    workspace = args.workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=workspace) as scratch:
        env = dict(os.environ, OPENSSL=str(Path(openssl).absolute()),
                   CARGO_TARGET_DIR=str(workspace), CARGO_NET_OFFLINE="true",
                   RUSTUP_AUTO_INSTALL="0", RUSTUP_TOOLCHAIN=TOOLCHAIN,
                   TEMP=scratch, TMP=scratch, TMPDIR=scratch)

        def invoke(*command, **options):
            return subprocess.run(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                  check=True, **options)

        version = invoke(env["OPENSSL"], "version", stdout=subprocess.PIPE, text=True).stdout.strip()
        check_openssl(version)
        print(version, flush=True)
        # Check local availability before calling the rustup proxy.
        invoke("rustup", "which", "--toolchain", TOOLCHAIN, "cargo", stdout=subprocess.DEVNULL)
        invoke("cargo", f"+{TOOLCHAIN}", "--version")
        for action in ("build", "test"):
            invoke("cargo", f"+{TOOLCHAIN}", action, "--offline", "--locked", "--release",
                   "-j", "2", "--manifest-path", MANIFEST)
        invoke(sys.executable, "-B", "-m", "unittest", "-v", "tools.r19.account_vectors_test")
        if args.reference is not None:
            exe = workspace / "release" / ("pq-verify.exe" if os.name == "nt" else "pq-verify")
            invoke(sys.executable, "-B", "-m", "tools.r19.account_policy",
                   args.reference, exe, args.anchor)


if __name__ == "__main__":
    run(arguments(sys.argv[1:]))
