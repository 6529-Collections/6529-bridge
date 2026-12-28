"""Bounded data encoding and signature verification. Only public keys are loaded."""

from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from eth_hash.auto import keccak

ZERO = bytes(32)
SIGNATURE = 7856
# DER SubjectPublicKeyInfo, SLH-DSA-SHA2-128s (2.16.840.1.101.3.4.3.20).
SPKI = bytes.fromhex("3030300b0609608648016503040314032100")


def check(ok, why):
    if not ok:
        raise ValueError(why)


def fields(obj, names):
    check(type(obj) is dict and obj.keys() == set(names.split()), "unexpected object fields")


def array(items, low, high):
    check(type(items) is list and low <= len(items) <= high, "list length")
    return items


def _unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def parse(data):
    check(type(data) is bytes and len(data) <= 5_000_000, "replay size")
    try:
        return json.loads(data.decode('utf-8'), object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError("JSON too deep") from exc


def blob(s, size=32, *, limit=4096):
    check(type(s) is str and s.startswith("0x") and len(s) % 2 == 0 and
          (len(s) == 2 + 2 * size if size is not None else 2 < len(s) <= 2 + 2 * limit),
          "hex size")
    value = bytes.fromhex(s[2:])
    check(value.hex() == s[2:], "noncanonical hex")
    return value


def uint(n, bits=64):
    check(type(n) is int and 0 <= n < 1 << bits, "integer range")
    return n


def u(n, length=8):
    return uint(n, 8 * length).to_bytes(length, "big")


def num(data):
    return int.from_bytes(data, "big")


def word(n):
    return u(n, 32)


def digest(data):
    return sha256(data).digest()


def tagged(domain, *words):
    return keccak(keccak(domain.encode("ascii")) + b''.join(words))


def node(a, b):
    return tagged("6529.MerkleNode.v1", a, b)


def list_root(domain, leaves):
    level = list(leaves)
    while len(level) > 1:
        level = [node(level[i], level[i + 1]) if i + 1 < len(level) else level[i]
                 for i in range(0, len(level), 2)]
    return tagged(domain, word(len(leaves)), level[0] if level else ZERO)


@lru_cache(maxsize=1)
def openssl():
    git = Path("C:/Program Files/Git/usr/bin/openssl.exe")
    binary = os.environ.get("OPENSSL") or (str(git) if git.exists() else shutil.which("openssl"))
    check(binary and Path(binary).is_absolute(), "set OPENSSL to an absolute path")
    algorithms = subprocess.run([binary, "list", "-signature-algorithms"], capture_output=True,
                                timeout=10, check=True)
    check(b"slh-dsa-sha2-128s" in algorithms.stdout.lower(), "requires SLH-DSA-SHA2-128s")
    return binary


@lru_cache(maxsize=512)
def signature(public, message, signed):
    """Verify pure SLH-DSA with empty context. Cache only successful exact byte triples."""
    check(len(public) == len(message) == 32 and public != ZERO and len(signed) == SIGNATURE,
          "signature dimensions")
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as temp:
        path = Path(temp)
        (path / 'pk.der').write_bytes(SPKI + public)
        (path / 'message').write_bytes(message)
        (path / 'sig').write_bytes(signed)
        result = subprocess.run(
            [openssl(), "pkeyutl", "-verify", "-pubin", "-inkey", "pk.der",
             "-keyform", "DER", "-sigfile", "sig", "-in", "message", "-rawin"],
            cwd=temp, capture_output=True, timeout=10)
    check(result.returncode == 0 and result.stdout.strip() == b"Signature Verified Successfully",
          "invalid SLH-DSA signature")
