"""Check the validator answers under explicit synthetic inputs. No finality check."""

from pathlib import Path
import struct
import unittest

from reader.codec import blob, check, list_root, parse
from standing.daily import DAILY_NETWORK, open_daily


REFERENCE = Path(__file__).resolve().parents[1] / "fixtures/r19/standing/reference.json"
ROOTS = [
    bytes.fromhex("4a7b67a16b3dcf55b50cc4a21d351536bd9023e86c1ba4d32f6b71ddfbdb3414"),
    bytes.fromhex("1299d07378dbff40cc7da8c1500df7f313d28118b64fbd0ceb348918eb17a23c"),
]
RULE = bytes([1]) * 32
A, B, C = (bytes([i]) * 20 for i in (0x11, 0x22, 0x33))


def fixture_caps(leaves, groups):
    """Independent arithmetic check for the test groups, with their assumed binding lists."""
    owners = {}
    for principal, wallets in enumerate(groups):
        for wallet in wallets:
            check(wallet not in owners, "duplicate wallet")
            owners[wallet] = principal
    totals = [0] * len(groups)
    clusters = {}
    for leaf in leaves.values():
        if leaf.wallet_count > 16:
            if leaf.wallet in owners:
                totals[owners[leaf.wallet]] += leaf.wallet_tdh
        else:
            clusters.setdefault(leaf.cid, []).append(leaf)
    for members in clusters.values():
        identity = members[0].identity_tdh
        check(all(m.wallet_count == len(members) and m.identity_tdh == identity for m in members),
              "incomplete or inconsistent cluster")
        total = sum(m.wallet_tdh for m in members)
        for principal in range(len(groups)):
            own = [m.wallet_tdh for m in members if owners.get(m.wallet) == principal]
            if len(own) == len(members):
                totals[principal] += identity
            elif total:
                totals[principal] += min(sum(own), identity * sum(own) // total)
    return totals


def proposed_level(value, cycle):
    """Decode just the proposed ten-byte payload, without granting it authority."""
    level, rule, applied = struct.unpack(">HII", blob(value, 10))
    check(rule == 1 and applied == cycle > 0, "old rule or cycle")
    return level


class StandingTest(unittest.TestCase):
    def setUp(self):
        self.data = parse(REFERENCE.read_bytes())

    def day(self, n):
        return open_daily(self.data["days"][n - 1], cycle=n, rule_id=RULE, export_hash=ROOTS[n - 1])

    def test_fixed_exports(self):
        self.assertEqual(self.data["schema"], "standing-reference-v1")
        self.assertEqual(self.data["evidence"], "synthetic-fixed-roots")
        self.assertEqual(self.data["ruleVersion"], 19)
        self.assertEqual(blob(self.data["network"]), b"\x07" * 32)
        self.assertEqual(blob(self.data["dailyNetwork"]), DAILY_NETWORK)
        self.assertEqual(list(map(blob, self.data["cycleRoots"])), ROOTS)
        self.assertEqual(blob(self.data["tdhExportAcc"]), list_root("6529.TdhCycleAcc.v1", ROOTS))
        self.assertIsNone(self.data["storedLevel"])
        self.assertIsNone(self.data["principalTDHCommitment"])
        first = self.day(1)
        self.assertEqual((first[A].wallet_tdh, first[B].wallet_tdh), (60, 40))
        self.assertEqual(first[A].cid, first[B].cid)
        self.assertEqual((first[A].identity_tdh, self.day(2)[A].identity_tdh), (91, 125))
        self.assertNotIn(b"\x44" * 20, first)

    def test_rust_snapshots(self):
        expected = [
            ("complete", 1, [[A, B], [C]], [91, 12], [4, 0]),
            ("rating_changed", 1, [[A, B], [C]], [91, 12], [1, 0]),
            ("partial", 1, [[A], [C]], [54, 12], [0, 0]),
            ("rebound", 1, [[A], [C, B]], [54, 48], [0, 1]),
            ("rollover", 2, [[A], [C, B]], [60, 52], [0, 2]),
        ]
        for snap, (name, cycle, groups, caps, levels) in zip(self.data["snapshots"], expected, strict=True):
            with self.subTest(case=name):
                self.assertEqual((snap["case"], snap["cycle"]), (name, cycle))
                rows = snap["principals"]
                self.assertEqual([blob(r["principal"]) for r in rows], [b"\xaa" * 32, b"\xbb" * 32])
                self.assertEqual([[blob(w, 20) for w in r["bound"]] for r in rows], groups)
                self.assertEqual(fixture_caps(self.day(cycle), groups), caps)
                self.assertEqual([int(r["principalTDH"]) for r in rows], caps)
                self.assertEqual([r["repPresent"] for r in rows], [True, False])
                self.assertEqual([r["repCount"] for r in rows], ["2", None])
                self.assertEqual([int(r["rep"]) for r in rows], [200 if name == "complete" else -55, 0])
                self.assertEqual([int(r["score"]) for r in rows], [int(rows[0]["rep"]) + caps[0], caps[1]])
                self.assertEqual([r["derivedLevel"] for r in rows], levels)
                self.assertEqual([proposed_level(r["proposedPayloadV1"], cycle) for r in rows], levels)

    def test_export_proof_inputs(self):
        # Rust verifies the TreeProof paths. Check which records and headers the fixture supplies.
        for index, snapshot in enumerate((0, 4)):
            ref = self.data["proofs"][index]
            cycle = index + 1
            self.assertEqual(ref["appStateRoot"], self.data["snapshots"][snapshot]["appStateRoot"])
            self.assertEqual(blob(ref["tdhExportHash"]), ROOTS[index])
            self.assertEqual(blob(ref["tdhExportAcc"]), list_root("6529.TdhCycleAcc.v1", ROOTS[:cycle]))
            self.assertEqual(blob(ref["metaValue"], 8), struct.pack(">HHI", 1, 1, cycle))
            day = blob(ref["dayValue"], 284)
            self.assertEqual(day[:4], bytes.fromhex("0d030001"))
            self.assertEqual(day[92:124], blob(self.data["days"][index]["walletRoot"]))
            self.assertEqual(int.from_bytes(day[124:128], "big"), len(self.day(cycle)))
            meta, daily = (blob(ref[k], None) for k in ("metaProof", "dayProof"))
            # StateProof v1 has a 38-byte prefix and 420 bytes of StateFields.
            self.assertEqual(meta[:458], daily[:458])
            self.assertEqual(meta[:4], bytes.fromhex("41140001"))
            self.assertEqual(meta[38:70], blob(ref["networkId"]))
            self.assertEqual(struct.unpack(">IQQ", meta[70:90]),
                             (ref["ruleVersion"], ref["height"], ref["nativeTime"]))
            self.assertEqual(meta[98:130], blob(ref["appStateRoot"]))
            self.assertEqual(meta[194:226], ROOTS[index])
            self.assertEqual(meta[226:258], blob(ref["tdhExportAcc"]))

    def test_level_boundaries(self):
        low, high = -(1 << 127), (1 << 127) - 1
        expected = [(-1, 0), (24_999_999, 99), (25_000_000, 100), (25_999_999, 100),
                    (26_000_000, 101), (low, 0), (high, 1910), (high, 1910)]
        self.assertEqual([(int(r["score"]), r["derivedLevel"]) for r in self.data["levelCases"]], expected)
        self.assertEqual(int(self.data["levelCases"][-1]["principalTDH"]), (1 << 128) - 1)

    def test_duplicate_bindings_and_missing_cluster_member(self):
        leaves = self.day(1)
        for groups in ([[A, A]], [[A], [A]]):
            with self.assertRaisesRegex(ValueError, "duplicate wallet"):
                fixture_caps(leaves, groups)
        del leaves[B]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            fixture_caps(leaves, [[A]])

    def test_stale_or_unavailable(self):
        day = self.data["days"][0]
        for cycle, rule, root in ((2, RULE, ROOTS[0]), (1, RULE, ROOTS[1]),
                                  (1, RULE, None), (1, bytes(32), ROOTS[0])):
            with self.assertRaises(ValueError):
                open_daily(day, cycle=cycle, rule_id=rule, export_hash=root)
        old = self.data["snapshots"][0]["principals"][0]["proposedPayloadV1"]
        for value in (old, "0x00040000000200000002", None):
            with self.assertRaises(ValueError):
                proposed_level(value, 2)

    def test_changed_header_and_missing_or_modified_leaf(self):
        day = self.data["days"][0]
        with self.assertRaisesRegex(ValueError, "daily export root"):
            open_daily(dict(day, totalTDH="104"), cycle=1, rule_id=RULE, export_hash=ROOTS[0])
        rows = day["wallets"]
        for change in (rows[1:], rows[::-1], [rows[0], rows[0], rows[2]],
                       [dict(rows[0], walletTDH="91"), *rows[1:]],
                       [dict(rows[0], identityTDH=str(1 << 64)), *rows[1:]]):
            with self.assertRaises(ValueError):
                open_daily(dict(day, wallets=change), cycle=1, rule_id=RULE, export_hash=ROOTS[0])
