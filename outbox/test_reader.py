import json
import unittest

from . import reader


class OutboxReaderTests(unittest.TestCase):
    def test_export_and_decoded_payloads(self):
        fixture = reader.verify(reader.FIXTURE.read_bytes())
        mint, withdrawal, call, void = map(reader.decode_payload, fixture["entries"])
        self.assertEqual(mint[1][1:], [1, reader.hx(reader.ALICE), 100])
        self.assertEqual(withdrawal[1][1:], [2, reader.hx(reader.BOB), 15])
        self.assertEqual(call[1][-3:], [100000, reader.hx(reader.keccak(reader.CALLDATA)), 0])
        self.assertEqual(void[1], [2, 0, fixture["entries"][2]["entryId"], 0])

    def test_promoted_leaf_and_later_opening(self):
        fixture = reader.verify(reader.FIXTURE.read_bytes())
        first, second, call, void = fixture["entries"]
        later = fixture["later"]
        def node(row):
            return bytes.fromhex(row["entryId"][2:])

        left = reader.commit("6529.MerkleNode.v1", node(first), node(second))
        self.assertEqual(call["siblings"], [reader.hx(left)])
        self.assertEqual(later["siblings"], [void["entryId"], reader.hx(left)])
        self.assertEqual(later["entryId"], call["entryId"])
        self.assertEqual(later["root"], void["root"])
        self.assertNotEqual(later["root"], call["root"])

    def test_open_all_entries_at_full_root(self):
        fixture = reader.verify(reader.FIXTURE.read_bytes())
        rows = reader.full_block_proofs(fixture)
        self.assertEqual(rows[2], fixture["later"])
        self.assertEqual(rows[3], fixture["entries"][3])
        for i, row in enumerate(rows):
            current = bytes.fromhex(row["entryId"][2:])
            for depth, sibling in enumerate(row["siblings"]):
                pair = (current, bytes.fromhex(sibling[2:]))
                if (i >> depth) & 1:
                    pair = pair[::-1]
                current = reader.commit("6529.MerkleNode.v1", *pair)
            root = reader.commit("6529.OutboxRoot.v2", 4, current)
            self.assertEqual(reader.hx(root), fixture["later"]["root"])

    def test_altered_data_and_omissions(self):
        for change in [
            lambda v: v["entries"][2].update(noticeSec=0),
            lambda v: v["entries"][3].update(payload=v["entries"][2]["payload"]),
            lambda v: v["entries"][1].update(register=v["entries"][2]["register"]),
            lambda v: v["later"]["siblings"].reverse(),
            lambda v: v["events"]["Burned"].update(blockNumber=103),
            lambda v: v["events"]["Consumed"]["topics"].append("0x00"),
            lambda v: v["events"].pop("DepositRefunded"),
            lambda v: v.update(testOnlyLineAdmission=1),
        ]:
            fixture = json.loads(reader.FIXTURE.read_bytes())
            change(fixture)
            altered = json.dumps(fixture, indent=2, sort_keys=True) + "\n"
            with self.assertRaises(ValueError):
                reader.verify(altered.encode("ascii"))
