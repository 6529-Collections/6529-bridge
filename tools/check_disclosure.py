"""Check the recorded release inputs offline, including source archives without Git."""

import hashlib
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
LEDGER = "third_party/disclosure.tsv"
SUFFIXES = {".json", ".jsonl", ".gz", ".xz", ".bin", ".abi", ".fri", ".patch", ".rs"}
GROUPS = {
    "aztec", "bridge", "build", "ethereum", "leanvm", "leanxmss", "native",
    "observations", "patch", "prover", "sepolia", "stream", "terms", "validator",
}


def selected(name):
    path = Path(name)
    return (path.suffix in SUFFIXES or path.name.startswith(("LICENSE", "NOTICE"))
            or name in {"third_party/MIT.txt", "tools/check_markdown_links.py",
                        "tools/test_check_markdown_links.py"}
            or (name.startswith("research/indexed/") and name.endswith(".sol")))


def inventory(root):
    if (root / ".git").exists():
        names = subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
        return {p for p in names.decode("utf8").split("\0") if p and selected(p)}
    # Run on a fresh archive before creating compiler output or installing dependencies.
    paths = (p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
    return {p for p in paths if selected(p)}


def verify(root):
    names = inventory(root)
    seen = set()
    rows = (root / LEDGER).read_text(encoding="utf8").splitlines()
    if not rows or rows[0] != "group\tpath\tsha256\tupstream\tupstream_sha256":
        raise ValueError("Unexpected disclosure header")
    for line in rows[1:]:
        group, name, digest, source, original = line.split("\t")
        if group not in GROUPS or name not in names or name in seen:
            raise ValueError(f"Unexpected disclosure row for {name}")
        seen.add(name)
        path = root / name
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Expected a local file for {name}")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Review changed bytes in {name}")
        module = Path(name).name
        verifier = name.startswith("research/indexed/") and (
            module.startswith("P128") or module in {"Initial.sol", "Burst.sol"}
        ) and name.endswith(".sol")
        if verifier != (group == "aztec"):
            raise ValueError(f"Check the source attribution for {name}")
        if group == "aztec":
            if not data.startswith(b"// SPDX-License-Identifier: MIT\n"):
                raise ValueError(f"Check the MIT identifier in {name}")
            upstream = {"Initial.sol": "P128WhirModule.sol", "Burst.sol": "Stage3Verifier.sol"}
            if source != "contracts/src/" + upstream.get(module, module) or len(original) != 64:
                raise ValueError(f"Missing upstream source for {name}")
            if bytes.fromhex(original).hex() != original:
                raise ValueError(f"Invalid upstream digest for {name}")
        elif (source, original) != ("-", "-"):
            raise ValueError(f"Unexpected verifier reference for {name}")
    if names != seen:
        raise ValueError(f"Classify new material in {sorted(names - seen)}")
    return len(seen)


if __name__ == "__main__":
    print(f"Matched {verify(ROOT)} disclosure records")
