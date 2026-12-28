"""Verify two published NIST ACVP SLH-DSA-SHAKE-128s examples offline.

Run with python -m checked_schedule.check_slh_acvp. These pure external
examples include contexts and long messages. The account verifier keeps
its separate empty-context, 32-byte application message profile.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .run_accounts import MANIFEST, TOOLCHAIN, check_openssl

# usnistgov/ACVP-Server at 3adf0837732eab0f801b387692b2db2166687208
# gen-val/json-files/SLH-DSA-sigVer-FIPS205/{prompt,expectedResults}.json
PROMPT = "42c00dcb860901b310ab6b3b3e25c6cb18d473306cb6a173a8675e93c88245ad"
RESULTS = "f7a5744806df55bd603fbefc637f438756246f963cd5160c5596ec3c7919d3fe"
CASES = {337: (6408, 141), 345: (6810, 136)}
# DER SubjectPublicKeyInfo prefix for id-slh-dsa-shake-128s.
SPKI = bytes.fromhex("3030300b060960864801650304031a032100")


def group(path, digest):
    with path.open("rb") as source:
        data = source.read(32 * 1024 * 1024)
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"unexpected NIST source SHA-256 for {path}")
    return next(g for g in json.loads(data)["testGroups"] if g["tgId"] == 25)


def examples(prompt, results):
    if (prompt["parameterSet"] != "SLH-DSA-SHAKE-128s"
            or prompt["signatureInterface"] != "external" or prompt["preHash"] != "pure"):
        raise ValueError("unexpected NIST profile")
    positive = [t["tcId"] for t in results["tests"] if t["testPassed"] is True]
    selected = [t for t in prompt["tests"] if t["tcId"] in CASES]
    if positive != list(CASES) or [t["tcId"] for t in selected] != positive:
        raise ValueError("expected NIST group 25 positive cases 337 and 345")
    for test in selected:
        case = test["tcId"]
        names = ("pk", "signature", "message", "context")
        fields = {name: bytes.fromhex(test[name]) for name in names}
        if tuple(len(fields[name]) for name in names) != (32, 7856, *CASES[case]):
            raise ValueError(f"unexpected NIST field lengths for case {case}")
        yield case, fields


def rustcrypto(scratch, invoke):
    # Cargo discovers the example only in this temporary copy of the locked package.
    package = scratch / "pq_verify"
    (package / "examples").mkdir(parents=True)
    (package / "src").mkdir()
    for name in ("Cargo.toml", "Cargo.lock", "src/main.rs"):
        shutil.copyfile(MANIFEST.parent / name, package / name)
    shutil.copyfile(Path(__file__).with_suffix(".rs"), package / "examples/check_slh_acvp.rs")
    invoke("rustup", "which", "--toolchain", TOOLCHAIN, "cargo", stdout=subprocess.DEVNULL)
    invoke("cargo", f"+{TOOLCHAIN}", "run", "--offline", "--locked", "--release", "-j", "2",
           "--manifest-path", package / "Cargo.toml", "--example", "check_slh_acvp", "--", scratch)


def run(args):
    cases = list(examples(group(args.prompt, PROMPT), group(args.results, RESULTS)))
    openssl = shutil.which(args.openssl)
    if not openssl:
        raise FileNotFoundError("select a local OpenSSL executable with --openssl")
    openssl = Path(openssl).absolute()
    workspace = args.workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=workspace) as directory:
        scratch = Path(directory)
        env = dict(os.environ, CARGO_TARGET_DIR=str(workspace / "slh-acvp-target"),
                   CARGO_NET_OFFLINE="true", RUSTUP_AUTO_INSTALL="0", RUSTUP_TOOLCHAIN=TOOLCHAIN,
                   TEMP=directory, TMP=directory, TMPDIR=directory)

        def invoke(*command, **options):
            return subprocess.run(command, cwd=scratch, env=env, stdin=subprocess.DEVNULL,
                                  check=True, **options)

        version = invoke(openssl, "version", stdout=subprocess.PIPE, text=True).stdout.strip()
        check_openssl(version)
        print(version, flush=True)
        for case, fields in cases:
            folder = scratch / str(case)
            folder.mkdir()
            for name, data in fields.items():
                (folder / name).write_bytes(data)
            (folder / "public.der").write_bytes(SPKI + fields["pk"])
            invoke(openssl, "pkeyutl", "-verify", "-rawin", "-pubin", "-keyform", "DER",
                   "-inkey", folder / "public.der", "-in", folder / "message",
                   "-sigfile", folder / "signature",
                   "-pkeyopt", "hexcontext-string:" + fields["context"].hex())
            print(f"OpenSSL verified SLH-DSA-SHAKE-128s group 25 case {case}", flush=True)
        if args.rustcrypto:
            rustcrypto(scratch, invoke)


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path, help="Private build and scratch directory")
    parser.add_argument("prompt", type=Path, help="NIST prompt.json")
    parser.add_argument("results", type=Path, help="NIST expectedResults.json")
    parser.add_argument("--openssl", default=os.getenv("OPENSSL") or "openssl",
                        help="OpenSSL 3.5 or later, defaults to OPENSSL or PATH")
    parser.add_argument("--rustcrypto", action="store_true",
                        help="Also check with the locked RustCrypto dependency")
    return parser.parse_args(argv)


if __name__ == "__main__":
    run(arguments())
