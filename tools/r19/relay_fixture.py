"""Pinned input for direct checkpoint delivery and historic claims."""
from hashlib import sha256

from eth_abi import decode
from reader.codec import check
from .compact import PACKAGE
from .sepolia import ROOT, raw

PACKAGE_SHA = "918ee29562be6924a0e21bf0a6a78344f95962edfb17a8d97056f3cab6e18784"
BOOTSTRAP = raw("2cc9ea72d7a9d0e039d00555818bf116ac35b5d2657e69b09d4840b184c309a2")


def checkpoint():
    source = (ROOT / "fixtures/r19/compact/proofnic.abi").read_bytes()
    check(sha256(source).hexdigest() == PACKAGE_SHA, "changed fixture")
    start, initial, body = decode(PACKAGE, source)
    check(initial[1][2:5] == (1847, 1793008800000, 231), "wrong local anchor")
    return start, initial, body
