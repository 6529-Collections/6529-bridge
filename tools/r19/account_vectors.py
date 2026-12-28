"""Public, reproducible account examples. Every synthetic label is a public seed."""

from hashlib import shake_256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from tools.dummy import ossl, sign


SUITE = "SLH-DSA-SHAKE-128s"
# DER SubjectPublicKeyInfo header for id-slh-dsa-shake-128s (2.16.840.1.101.3.4.3.26).
_SPKI = bytes.fromhex("3030300b060960864801650304031a032100")


def _dummy(label):
    if type(label) is not str or not label.isascii() or not 1 <= len(label) <= 128:
        raise ValueError("expected a short public ASCII test label")
    seed = shake_256(b"6529 public account test v1 " + label.encode("ascii")).hexdigest(48)
    pem = ossl("genpkey", "-algorithm", SUITE, "-pkeyopt", "hexseed:" + seed)
    der = ossl("pkey", "-pubout", "-outform", "DER", data=pem)
    if not der.startswith(_SPKI) or len(der) != len(_SPKI) + 32:
        raise ValueError("wrong OpenSSL account key profile")
    return der[len(_SPKI):], pem


def public_key(label: str) -> bytes:
    """Return a raw 32-byte public key for an explicitly synthetic label."""
    return _dummy(label)[0]


def vector(label: str, digest: bytes) -> dict[str, str]:
    """Sign a caller-bound application digest using pure SLH-DSA and empty context."""
    if type(digest) is not bytes or len(digest) != 32:
        raise ValueError("expected 32 application bytes")
    key, pem = _dummy(label)
    signature = sign(pem, digest)  # Also verifies with OpenSSL.
    if len(signature) != 7856:
        raise ValueError("wrong account signature size")
    return dict(suite=SUITE, key=key.hex(), message=digest.hex(), signature=signature.hex())


def verify(records: list[dict], executable: Path) -> None:
    """Check signatures with RustCrypto. The caller binds expected keys and digests."""
    if type(records) is not list or not 1 <= len(records) <= 64:
        raise ValueError("expected 1 to 64 account records")
    with TemporaryDirectory() as scratch:
        path = Path(scratch) / "account.json"
        path.write_text(json.dumps(records), encoding="ascii")
        result = subprocess.run(
            [Path(executable).resolve(strict=True), "--account-shake-128s", path],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
        )
    if result.returncode or result.stdout.strip() != f"Verified {len(records)} {SUITE} signatures".encode():
        raise ValueError("account verification failed")
