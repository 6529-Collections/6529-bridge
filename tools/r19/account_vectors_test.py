"""Offline OpenSSL/RustCrypto interoperability tests. Build pq-verify first."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.dummy import ROOT
from .account_vectors import SUITE, public_key, vector, verify


TARGET = Path(os.getenv("CARGO_TARGET_DIR", ROOT / "work/pq-account-target"))
EXE = TARGET / "release" / ("pq-verify.exe" if os.name == "nt" else "pq-verify")


def bridge_accepts(record):
    with TemporaryDirectory() as scratch:
        path = Path(scratch) / "legacy.json"
        path.write_text(json.dumps([record]), encoding="ascii")
        return subprocess.run([EXE.resolve(strict=True), path], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=60).returncode == 0


class AccountVectors(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = vector("synthetic-root", bytes(range(32)))
        cls.control = vector("synthetic-control", bytes(32))

    def test_openssl_to_rustcrypto(self):
        # Public test outputs from OpenSSL 3.5.6, deterministic signing.
        self.assertEqual(self.root["key"], "e7a1056145ae60c0ca5e737232b166e8ee9f158bee376d40d942e9b968919bab")
        self.assertEqual(sha256(bytes.fromhex(self.root["signature"])).hexdigest(),
                         "b67e97156cfe4b664eb443d4fb2b4c32375050ed3a3f5f0a63ae930444d5998e")
        self.assertEqual(public_key("synthetic-root").hex(), self.root["key"])
        self.assertNotEqual(self.root["key"], self.control["key"])
        verify([self.root, self.control], EXE)

    def test_equal_lengths_do_not_select_suite(self):
        fixture = (ROOT / "fixtures/sig.bin").read_bytes()
        bridge = dict(key=fixture[:32].hex(), message="00" * 32, signature=fixture[32:].hex())
        self.assertTrue(bridge_accepts(bridge))
        stripped = {k: v for k, v in self.control.items() if k != "suite"}
        for field in bridge:
            self.assertEqual(len(bridge[field]), len(stripped[field]))
        self.assertFalse(bridge_accepts(self.control))
        self.assertFalse(bridge_accepts(stripped))
        for row in (bridge, dict(bridge, suite=SUITE), stripped, dict(self.control, suite="SLH-DSA-SHA2-128s")):
            with self.assertRaises(ValueError):
                verify([row], EXE)

    def test_checks_every_record_and_field(self):
        for field in ("key", "message", "signature"):
            mixed = dict(self.control, **{field: self.root[field]})
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify([self.root, mixed], EXE)
        with self.assertRaises(ValueError):
            verify([], EXE)

    def test_rejects_invalid_test_inputs(self):
        for label in ["", "x" * 129, 42, bytes(32)]:
            with self.assertRaises(ValueError):
                public_key(label)
        for digest in [None, b"", bytes(31), bytes(33), bytearray(32)]:
            with self.assertRaises(ValueError):
                vector("synthetic-root", digest)
