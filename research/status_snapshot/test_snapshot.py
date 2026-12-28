"""Public synthetic status, authenticated execution storage and exact SDK handoff."""

import json
import unittest
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from eth_hash.auto import keccak

from ethproof import sepolia_rotation as rotation
from ethproof import sepolia_status as status
from ethproof.receipts import _rlp
from ethproof.sepolia_storage import inclusion
from reader.codec import blob, num, parse, word

from . import CHECKPOINT, _bundle, _latest, replay, validator
from .__main__ import emit


class StatusSnapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = status.verified()
        cls.files = replay(CHECKPOINT, export_validator=True)
        # Same field order, formatting and trailing LF as the separate research CLI.
        cls.report = validator._expected(cls.result)
        cls.report_bytes = (json.dumps(cls.report, indent=2) + "\n").encode("ascii")

    def test_exact_outputs_and_independent_wallet_record(self):
        expected = {
            "bundle.json": "eefbc47dc6cdb98deb2671af7716b2650bc7d2ea355ccd9489dc0d8d3e00ee58",
            "latest.abi": "08baba98c513f484b719b1485358df8770efabf352ab29f0d7ade882300fb9e1",
            "snapshot.json": "75a18c3751f4010fea752b91d50865a89d8933b04b88595319b5dd7bc118c58d",
            "observation.json": "e5bf430c2304267001bf379cfa1a56dcf8621ff12602918b65a971d6a732be92",
            "policy.json": "4d30f1257d134d3c63d25eba60e870e1f75a8a24c44a07cb094b06a502066106",
            "validator-proof.json": "1080b43d960faef1233393c5ad6d613f5aa77f06b32cff9e3717a2047f5a2f25",
        }
        self.assertEqual(
            {k: sha256(v).hexdigest() for k, v in self.files.items()}, expected
        )
        words = self.result.source_words
        clock = b"".join(word(num(words[3][i : i + 8])) for i in (24, 16, 8, 0))
        self.assertEqual(
            self.files["latest.abi"], b"".join(words[:3]) + clock + b"".join(words[4:])
        )
        bundle = parse(self.files["bundle.json"])
        self.assertEqual(len(bundle["proofs"]), 13)
        self.assertTrue(all(row["member"] is True for row in bundle["proofs"]))
        state = parse(self.files["snapshot.json"])["state"]
        for name in ("nativeTimeMs", "epoch", "blockRoot", "stateRoot"):
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "SDK checkpoint"),
            ):
                _bundle({**state, name: "0"})
        for changed in (
            words[:-1],
            words[::-1],
            (*words[:3], words[3][::-1], *words[4:]),
            (*words[:-1], word(2)),
        ):
            with self.assertRaises(ValueError):
                _latest(changed)

    def test_observer_clock_is_distinct_from_the_authenticated_block_timestamp(self):
        snapshot, clock = (
            parse(self.files[f"{name}.json"]) for name in ("snapshot", "observation")
        )
        self.assertEqual(
            int(snapshot["ethereumTimeMs"]), 1000 * self.result.head.timestamp
        )
        observed = int(clock["observedAtMs"])
        received = int(clock["receiptAtMs"])
        self.assertEqual(observed, int(snapshot["verifiedAtMs"]))
        self.assertEqual(received - self.result.calls[3].timestamp * 1000, 617)
        self.assertEqual(
            observed - int(snapshot["state"]["nativeTimeMs"]), 5_038_601_141
        )
        self.assertEqual(
            datetime.fromtimestamp(observed // 1000, UTC).isoformat(),
            "2026-12-23T18:16:41+00:00",
        )
        self.assertEqual(observed % 1000, 141)

    def test_validator_input_replays_the_separate_beacon_start_and_storage_paths(self):
        proof = parse(self.files["validator-proof.json"])
        self.assertEqual(proof["format"], "sepolia-storage-v1")
        self.assertFalse({"checkpoint", "slot", "asOfSlot"} & proof.keys())
        store = rotation._bootstrap(json.loads(proof["bootstrap"]))
        self.assertEqual(store.head.root, blob(CHECKPOINT))
        for update in [*proof["updates"], proof["finality"]]:
            store = rotation.advance(store, json.loads(update), current_slot=11_859_681)
        encoded = blob(proof["header"], None)
        self.assertEqual(keccak(encoded), store.head.execution_hash)
        header = _rlp(encoded)
        self.assertEqual(
            (header[3], num(header[8])), (self.result.head.state_root, 12_397_772)
        )
        account = proof["account"]
        _, _, root, code = inclusion(header[3], status.SOURCE, account["accountProof"])
        self.assertEqual(
            (code, root), (status.SOURCE_CODE, blob(account["storageHash"]))
        )
        for k, row, expected in zip(
            range(22, 31),
            account["storageProof"],
            self.result.source_words,
            strict=True,
        ):
            self.assertEqual(blob(row["key"]), word(k))
            self.assertEqual(
                inclusion(root, word(k), row["proof"]).rjust(32, b"\0"), expected
            )
            self.assertEqual(int(row["value"], 16), num(expected))

    def test_report_cannot_supply_the_trust_anchor_or_replace_replay(self):
        self.assertEqual(
            sha256(self.report_bytes).hexdigest(),
            "ff4de72d8caff7a9064f8b7ab0fdf7a6d86df9be4fa5043f5d15a27d232d3f50",
        )
        with self.assertRaisesRegex(ValueError, "beacon checkpoint"):
            replay(self.report["finalizedRoot"], validator_report=self.report_bytes)
        with (
            patch.object(status, "SOURCE_CODE", status.APP_CODE),
            self.assertRaisesRegex(ValueError, "deployment"),
        ):
            replay(CHECKPOINT, validator_report=self.report_bytes)
        with (
            patch.object(
                status, "verified", side_effect=ValueError("no sealed evidence")
            ),
            self.assertRaisesRegex(ValueError, "no sealed evidence"),
        ):
            replay(CHECKPOINT, validator_report=self.report_bytes)

    def test_report_checks_every_value_order_and_type(self):
        rows = self.report["storage"]
        bad = [{k: "different"} for k in self.report]
        bad += [
            {"storage": rows[::-1]},
            {"storage": rows[:-1]},
            {"status": "verified"},
            {"chainId": 11155111.0},
            {"storage": [{**rows[0], "present": 1}, *rows[1:]]},
        ]
        for i in range(len(rows)):
            for field in ("value", "key"):
                changed = [*rows]
                changed[i] = {**rows[i], field: "0x" + "00" * 32}
                bad.append({"storage": changed})
        for i, update in enumerate(bad):
            with self.subTest(index=i), self.assertRaises(ValueError):
                validator.compare(
                    self.result, json.dumps({**self.report, **update}).encode()
                )
        for raw in (
            b"",
            b" " * (validator.LIMIT + 1),
            b'{"chainId":11155111,' + self.report_bytes[1:],
        ):
            with self.assertRaises(ValueError):
                validator.compare(self.result, raw)

    def test_cli_handoff_uses_new_directory_and_the_same_accepted_bytes(self):
        with TemporaryDirectory() as name:
            out = Path(name) / "capture"
            report = Path(name) / "report.json"
            report.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                emit(out, CHECKPOINT, report)
            self.assertFalse(out.exists())
            report.write_bytes(self.report_bytes)
            result = emit(out, CHECKPOINT, report, True)
            self.assertTrue(result["validatorCompared"])
            self.assertEqual(
                {p.name: p.read_bytes() for p in out.iterdir()}, self.files
            )
            args = result["sdkArgs"]
            self.assertEqual(
                (args[0], args[4], args[6], args[-1]),
                ("freshness", "232", "finalized", result["snapshotSha256"]),
            )
            self.assertEqual(result["validatorArgs"].count("--key"), 9)
            with self.assertRaises(FileExistsError):
                emit(out, CHECKPOINT)
