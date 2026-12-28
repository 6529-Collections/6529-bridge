"""Pure export adapter checks with generated data and the published ABI."""

from pathlib import Path
from unittest import TestCase

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import node, tagged, u, word
from tools.r19.shs_cost import hx, raw

from .build import EXPORT, versioned
from .native import N, daily


def fixture():
    rows = [
        {"wallet": hx(u(i, 20)), "tdh": 10 * i, "cid": hx(word(i + 1))}
        for i in range(1, N + 1)
    ]
    leaves = [
        keccak(
            encode(
                ["bytes32", "address", "bytes32", "uint64", "uint64", "uint8"],
                [
                    keccak(b"6529.TdhWalletLeaf.v1"),
                    row["wallet"],
                    raw(row["cid"]),
                    row["tdh"],
                    row["tdh"],
                    1,
                ],
            )
        )
        for row in rows
    ]
    level = leaves
    while len(level) > 1:
        level = [node(level[j], level[j + 1]) for j in range(0, len(level), 2)]
    item = b"".join(
        (
            u(1, 2),
            u(2, 4),
            u(172800),
            word(1),
            u(17),
            word(2),
            u(172799),
            tagged("6529.TdhWalletRoot.v1", word(N), level[0]),
            u(N, 4),
            u(N, 4),
            u(sum(row["tdh"] for row in rows)),
            word(3),
            u(0, 4),
            bytes(108),
        )
    )
    return {"systemItem": hx(item), "day": 2, "wallets": rows}, leaves


class DailyTest(TestCase):
    def test_paths(self):
        day, leaves = fixture()
        table = daily(day)
        self.assertEqual(table.header[:5], (2, word(1), 17, word(2), 172799))
        for i in (0, 511, 512, 1023):
            standing, j, path = table.opening(i)
            self.assertEqual(standing, (word(i + 2), (i + 1) * 10, (i + 1) * 10, 1))
            self.assertEqual(len(path), 10)
            digest = leaves[i]
            for sibling in path:
                digest = node(sibling, digest) if j & 1 else node(digest, sibling)
                j >>= 1
            self.assertEqual(
                tagged("6529.TdhWalletRoot.v1", word(N), digest), table.wallet_root
            )
        for j in (-1, N):
            with self.assertRaisesRegex(ValueError, "index"):
                table.opening(j)

    def test_day_order_duplicate_and_leaf(self):
        day, _ = fixture()
        with self.assertRaisesRegex(ValueError, "boundary"):
            daily({**day, "day": 1})
        rows = day["wallets"]
        for edit in ([rows[1], rows[0]], [rows[0], {**rows[1], "cid": rows[0]["cid"]}]):
            with self.assertRaisesRegex(ValueError, "singleton"):
                daily({**day, "wallets": edit + rows[2:]})
        rows[0]["tdh"] += 1
        rows[1]["tdh"] -= 1
        with self.assertRaisesRegex(ValueError, "wallet root"):
            daily(day)

    def test_version_only(self):
        before = Path(EXPORT).read_text(encoding="utf8")
        self.assertEqual(versioned(before).replace("!= 35", "!= 31"), before)
        with self.assertRaisesRegex(ValueError, "V31 source"):
            versioned(before + " ")
