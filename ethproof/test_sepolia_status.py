"""Public Sepolia transaction, event, fee and ten-slot historical proof checks."""

from copy import deepcopy
import gzip
import unittest

from eth_abi import decode

from reader.codec import num, word
from . import sepolia_status as pilot


class StatusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = pilot.verified()
        cls.update, cls.headers, cls.paths = pilot._load()
        cls.store, _ = pilot.rotation.replay()
        cls.final = pilot.rotation.advance(cls.store, cls.update, current_slot=pilot.AS_OF_SLOT).head
        _, cls.history = pilot._history(cls.final, cls.headers)
        _, cls.payloads = pilot._calls(cls.history, cls.paths[:12])

    def test_exact_head_and_separate_execution_slot(self):
        result = self.result
        self.assertEqual((self.store.period, result.participants), (1447, 461))
        self.assertEqual((result.head.slot, result.head.execution_slot), (11_859_616, 11_859_615))
        self.assertEqual((result.head.block_number, result.head.timestamp), (12_397_772, 1_798_048_980))
        self.assertEqual(result.head.state_root.hex(),
                         "b66146a993087f87e8486c2de6e9e05104d54d820ad8bdd4e150baedf067c252")
        self.assertEqual(list(self.history), list(range(12_397_772, 12_397_741, -1)))

    def test_fees_use_each_preceding_receipt(self):
        calls = self.result.calls
        self.assertEqual([(c.block_number, c.transaction_index, c.transaction_hash.hex()) for c in calls],
                         list(pilot.CALLS))
        self.assertEqual([c.gas_used for c in calls], [14_660_783, 63_177_556, 22_530_755, 16_206_250])
        self.assertEqual([c.fee_wei for c in calls],
                         [294_637_755_951, 1_270_816_538_940, 453_318_790_600, 326_150_781_250])
        self.assertEqual(sum(c.fee_wei for c in calls), 2_344_923_866_741)
        self.assertEqual(sum(c.gas_used for c in calls), 116_575_344)

    def test_finalized_words_match_source_events_and_historical_observation(self):
        result = self.result
        words = result.source_words
        self.assertEqual(len(words), 9)
        self.assertEqual([len(c.logs) for c in result.calls], [0, 1, 0, 4])
        authorized, = result.calls[1].logs
        realized, justified, advanced, recorded = result.calls[3].logs
        self.assertEqual(authorized.topics[1:], (word(20752), words[6], pilot.status.BEFORE))
        self.assertEqual(realized.topics[1:], (word(232), words[1]))
        self.assertEqual(justified.topics[1:], (word(234), realized.data[32:]))
        self.assertEqual(decode(["uint64"] * 4, justified.data), (108222, 123900, 123900, 0))
        self.assertEqual(advanced.topics[1:], (words[1], word(1855)))
        self.assertEqual(advanced.data[:32], words[2])
        self.assertEqual([num(words[3][i:i+8]) for i in range(0, 32, 8)],
                         [1_793_011_200_000, 1855, 1856, 232])
        self.assertEqual((num(words[4]), num(words[8])), (7, 1))
        self.assertEqual(recorded.topics[1:3], (words[1], result.digest))
        self.assertEqual(result.digest.hex(), "0830b615d64bc859cf4bc45f29e102c61fd64c264247942cf30fa58ab7820532")
        self.assertEqual(decode([pilot.status.OBS], recorded.data), (result.values,))
        self.assertEqual(result.values[1:], (36, 17, 17, 20752, 24540, 24540))

    def test_reject_earlier_clock_and_other_finality(self):
        with self.assertRaisesRegex(ValueError, "slot order"):
            pilot.rotation.advance(self.store, self.update, current_slot=pilot.AS_OF_SLOT - 1)
        with self.assertRaisesRegex(ValueError, "different finalized head"):
            pilot._history(self.store.head, self.headers)
        update = deepcopy(self.update)
        update["data"]["finality_branch"][0] = "0x" + "00" * 32
        with self.assertRaisesRegex(ValueError, "finality branch"):
            pilot._verify(self.store, update, self.headers, self.paths)

    def test_reject_missing_or_out_of_order_parent(self):
        with self.assertRaisesRegex(ValueError, "header count"):
            pilot._history(self.final, self.headers[:-1])
        for i in (0, 15, 30):
            headers = list(self.headers)
            headers[i] = self.headers[i - 1]
            with self.subTest(position=i), self.assertRaisesRegex(ValueError, "parent hash"):
                pilot._history(self.final, headers)

    def test_reject_wrong_transaction_receipt_or_gas_path(self):
        for i in range(12):
            paths = self.paths[:12]
            paths[i] = paths[(i + 3) % 12]
            with self.subTest(path=i), self.assertRaises(ValueError):
                pilot._calls(self.history, paths)
        with self.assertRaisesRegex(ValueError, "transaction path count"):
            pilot._calls(self.history, self.paths[:11])

    def test_reject_reordered_slots_or_unpinned_runtime(self):
        root = self.result.head.state_root
        paths = self.paths[12:22]
        with self.assertRaisesRegex(ValueError, "account code hash"):
            pilot._storage(root, pilot.SOURCE, pilot.APP_CODE, range(22, 31), paths)
        with self.assertRaisesRegex(ValueError, "storage path count"):
            pilot._storage(root, pilot.SOURCE, pilot.SOURCE_CODE, range(22, 31), paths[:-1])
        for i in range(10):
            changed = list(paths)
            changed[i] = paths[(i + 1) % 10]
            with self.subTest(path=i), self.assertRaises(ValueError):
                pilot._storage(root, pilot.SOURCE, pilot.SOURCE_CODE, range(22, 31), changed)
        with self.assertRaises(ValueError):
            pilot._storage(root, pilot.APP, pilot.APP_CODE, [1], self.paths[22:])

    def test_reject_altered_creation_code_constructor_or_record_data(self):
        start, initial, update, proof, _ = pilot.status.inputs()
        for i in range(4):
            for offset in (0, -1):
                changed = list(self.payloads)
                body = bytearray(changed[i])
                body[offset] ^= 1
                changed[i] = bytes(body)
                with self.subTest(call=i, offset=offset), self.assertRaises(ValueError):
                    pilot._payloads(changed, start, initial, update, proof)

    def test_reject_another_native_opening_or_incomplete_signed_suffix(self):
        update = pilot.status.inputs()[2]
        (link,), = decode([pilot.compact.LINK + "[]"], update)
        wrong = list(link)
        proofs = list(link[5])
        proofs[7], proofs[8] = proofs[8], proofs[7]
        wrong[5] = proofs
        with self.assertRaisesRegex(ValueError, "proof header"):
            pilot._support(wrong)
        with self.assertRaisesRegex(ValueError, "different realized target"):
            pilot._support((*link[:-1], link[-1][:-1]))

    def test_node_table_has_no_duplicate_unused_or_unresolved_nodes(self):
        with gzip.open(pilot.FILE) as stream:
            _, _, nodes, refs = pilot._rlp(stream.read())
        self.assertEqual((len(nodes), len(refs), sum(map(len, refs))), (66, 24, 85))
        self.assertEqual(pilot._paths(nodes, refs), self.paths)
        for table in (nodes + [nodes[0]], nodes + [b"extra"], nodes[:-1]):
            with self.subTest(size=len(table)), self.assertRaises(ValueError):
                pilot._paths(table, refs)
        with self.assertRaisesRegex(ValueError, "path count"):
            pilot._paths(nodes, refs[:-1])
