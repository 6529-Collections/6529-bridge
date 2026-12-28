"""Deterministic checks without scale files, receipts, a compiler, or a running node."""

from hashlib import sha256
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

from eth_hash.auto import keccak

from .audit import (
    EXPECTED_ERRORS,
    audit,
    check_bill,
    check_groups,
    check_totals,
    static,
)
from .controls import check_controls
from .fixture import BATCH, PINS, WIDTH, expected, groups, validate
from .local import CAP, SENDERS, calldata, hx, tx
from .run import group_totals, run


class FixtureTests(TestCase):
    def test_schedule_transcript(self):
        # Independent SHA-256 of [0:45] || [85:129] from each original n401 row.
        # These fields omit public keys and all signature bytes after the leaf.
        digest = sha256()
        voters = []
        for prefix, message, leaf in expected(401):
            slot = int.from_bytes(prefix[1:9], "big")
            self.assertEqual(leaf, (slot - 8) % 4)
            if prefix[0] == 1:
                voters.append(int.from_bytes(prefix[9:13], "big"))
            digest.update(prefix + message + leaf.to_bytes(4, "big"))
        self.assertEqual(sorted(voters), list(range(401)))
        self.assertEqual(
            digest.hexdigest(),
            "aecc6f0994cdd8e13096ffb13b44c237e9ecdb8100da85b493dc8b0693d8950f",
        )

    def test_exact_byte_coverage(self):
        # Range slices represent offsets without allocating the five payloads.
        calls = {401: 8, 1000: 24, 2000: 40, 4096: 80, 13796: 264}
        self.assertEqual(PINS.keys(), calls.keys())
        for n, count in calls.items():
            raw = range((n + 16) * WIDTH)
            batches = list(groups(n, raw))
            self.assertEqual(len(batches), count)
            pos = 0
            for slot, offset, span in batches:
                j = slot - 8
                self.assertIn(j, range(8))
                start = (n * j // 8 + 2 * j) * WIDTH
                end = (n * (j + 1) // 8 + 2 * (j + 1)) * WIDTH
                self.assertEqual(pos, start + offset * WIDTH)
                self.assertEqual(span, range(pos, min(pos + 53 * WIDTH, end)))
                pos = span.stop
            self.assertEqual(pos, len(raw))

    def test_refuse_bad_inputs(self):
        for length in (0, WIDTH * 417 - 1, WIDTH * 417 + 1):
            with self.assertRaisesRegex(ValueError, "fixture size"):
                list(groups(401, range(length)))
        with self.assertRaisesRegex(ValueError, "fixture pin"):
            validate(401, bytes(WIDTH * 417), {"sha256": PINS[401]})
        # A bad manifest must fail before the output directory or node exists.
        metadata, dest = Mock(), Mock()
        metadata.read_bytes.return_value = b"{}"
        with self.assertRaisesRegex(ValueError, "metadata pin"):
            run(None, metadata, None, dest)
        dest.mkdir.assert_not_called()

    def test_control_requests(self):
        # Inspect request generation only. No signature is synthesized or verified.
        row = bytes([1]) + (8).to_bytes(8, "big") + bytes(WIDTH - 9)
        local = Mock()
        gate = "0x" + "ab" * 20
        result = check_controls(local, gate, 401, row)
        self.assertEqual(result, EXPECTED_ERRORS)
        self.assertEqual(local.call.call_count, 24)
        for a, b in zip(
            local.call.call_args_list[::2], local.call.call_args_list[1::2], strict=True
        ):
            first, second = a.args[0], b.args[0]
            self.assertEqual((first["from"], second["from"]), SENDERS)
            self.assertEqual(first["data"], second["data"])
            self.assertEqual(first["to"], gate)
            self.assertEqual(a.kwargs["error"], b.kwargs["error"])


class CostTests(TestCase):
    def test_wire_limit(self):
        self.assertEqual(BATCH, 53)
        full = calldata(1000, 8, 0, bytes(WIDTH * BATCH))
        too_big = calldata(1000, 8, 0, bytes(WIDTH * (BATCH + 1)))
        self.assertEqual(full[:4].hex(), "1016c37b")
        self.assertEqual((len(full), len(too_big), CAP), (126788, 129188, 128000))
        self.assertEqual(tx(None, full, SENDERS[0])["value"], "0x0")
        with self.assertRaisesRegex(ValueError, "bounds"):
            tx(None, too_big, SENDERS[1])
        with self.assertRaisesRegex(ValueError, "bounds"):
            tx(None, full, "unknown")

    def test_data_floor_and_receipt_totals(self):
        # Inert framing bytes. This is a bookkeeping example, never an EVM input.
        records = bytes(WIDTH - 1) + b"\xff"
        data = calldata(401, 8, 0, records)
        zeros = data.count(0)
        other = len(data) - zeros
        charge = 21000 + 10 * zeros + 40 * other
        bill = {
            "slot": 8,
            "offset": 0,
            "rows": 1,
            "bytes": len(data),
            "nonzero": other,
            "calldataKeccak": hx(keccak(data)),
            "rowsKeccak": hx(keccak(records)),
            "gas": charge,
            "floor": charge,
            "intrinsic": 21000 + 4 * zeros + 16 * other,
            "executionGas": 100,
            "encodeMs": 0,
            "ethCallMs": 0,
            "receiptMs": 0,
            "inputAuditMs": 0,
        }
        check_bill(bill, 401, records)
        for key in ("offset", "gas", "intrinsic", "floor", "bytes", "nonzero"):
            with self.subTest(field=key), self.assertRaises(ValueError):
                check_bill({**bill, key: bill[key] + 1}, 401, records)
        with self.assertRaisesRegex(ValueError, "group digest"):
            check_bill(dict(bill, rowsKeccak=""), 401, records)
        summary = group_totals([bill, bill])
        check_totals(summary, [bill, bill])
        self.assertEqual(summary["gas"], 2 * charge)
        for key in (
            "duties",
            "calldata",
            "maxGas",
            "floorBound",
            "calls",
            "executionGas",
        ):
            with self.subTest(field=key), self.assertRaises(ValueError):
                check_totals({**summary, key: summary[key] + 1}, [bill, bill])

    def test_replay_boundaries(self):
        with self.assertRaisesRegex(ValueError, "distinct"):
            audit(None, Path("."), Path("."))
        self.assertEqual(static({"a": [{"wallMs": 0, "gas": 7}]}), {"a": [{"gas": 7}]})
        for count, offset in ((1, 0), (52, 1), (53, 0), (52, -1)):
            with self.subTest(rows=count, offset=offset), self.assertRaises(ValueError):
                check_groups(
                    401, b"", [{"slot": 8, "rows": count, "offset": offset}], {}, set()
                )
