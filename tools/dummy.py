"""Public test vectors only. Derive the same deliberately public keys on every run."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from eth_abi import encode
from eth_hash.auto import keccak

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures"
GIT_SSL = Path("C:/Program Files/Git/usr/bin/openssl.exe")
OPENSSL = os.environ.get("OPENSSL") or (str(GIT_SSL) if GIT_SSL.exists() else shutil.which("openssl"))
WEIGHTS = (3, 3, 3, 3, 3, 2, 1)


def ossl(*args, data=None):
    return subprocess.run([OPENSSL, *args], input=data, check=True, stdout=subprocess.PIPE).stdout


def key(i):
    # OpenSSL's hexseed is a public deterministic test input. No wallet or keystore.
    seed = hashlib.shake_256(f"public bridge test {i}".encode()).hexdigest(48)
    pem = ossl("genpkey", "-algorithm", "SLH-DSA-SHA2-128s", "-pkeyopt", "hexseed:" + seed)
    return ossl("pkey", "-pubout", "-outform", "DER", data=pem)[-32:], pem


def sign(public_dummy, digest):
    assert len(digest) == 32
    scratch = ROOT.parent.parent / "work" if ROOT.parent.name == "outputs" else ROOT / "work"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as directory:
        p = Path(directory)
        (p / "key").write_bytes(public_dummy)
        (p / "msg").write_bytes(digest)
        base = ("-rawin", "-inkey", p / "key", "-in", p / "msg")
        sig = ossl("pkeyutl", "-sign", *base, "-pkeyopt", "deterministic:1")
        assert len(sig) == 7856
        (p / "sig").write_bytes(sig)
        ossl("pkeyutl", "-verify", *base, "-sigfile", p / "sig")
        return sig


def roster(keys):
    return keccak(encode(["bytes32[7]", "uint64[7]"], [[k[0] for k in keys], WEIGHTS]))


def vectors(keys):
    print("Public test roster", roster(keys).hex())
    for i, (pk, _) in enumerate(keys):
        print(i, pk.hex())
    (FIX / "sig.bin").write_bytes(keys[0][0] + sign(keys[0][1], bytes(32)))


if __name__ == "__main__":
    vectors([key(i) for i in range(len(WEIGHTS))])
