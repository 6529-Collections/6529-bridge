"""Keep the trusted Sepolia block, storage proof and source opening together."""

from copy import deepcopy
from dataclasses import replace
from unittest import TestCase

from eth_abi import decode

from . import sepolia_storage as state


class TestSepoliaStorage(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.block = state.finalized_block()
        cls.data = state.parse(state.PATH.read_bytes())
        cls.replay = decode(state.REPLAY, state.FIXTURE.read_bytes())

    def test_authenticated_scores_and_clock(self):
        readings = state.read_at(self.block, self.data, self.replay)
        self.assertEqual([(r.height, r.rating, r.raters) for r in readings], [(12, 31, 1), (36, 27, 1), (46, 36, 1)])
        self.assertEqual([r.accepted - r.scheduled for r in readings], [100, 184, 152])
        self.assertEqual(self.block.timestamp - readings[-1].scheduled, 8276)
        self.assertGreater(readings[1].accepted - readings[1].scheduled, state.MAX_AGE)
        self.assertGreater(self.block.timestamp - readings[-1].scheduled, state.MAX_AGE)

    def test_wrong_block_number_or_another_state_root(self):
        for block in (replace(self.block, block_number=12396412),
                      replace(self.block, state_root=self.block.receipts_root)):
            with self.assertRaises(ValueError):
                state.read_at(block, self.data, self.replay)

    def test_no_extra_or_missing_nodes(self):
        for name, part in [(state.FRESH, "1"), (state.STREAM, "10"), (state.READER, None)]:
            for remove in [True, False]:
                data = deepcopy(self.data)
                path = data[name]["storage"][part] if part else data[name]["account"]
                if remove:
                    path.pop()
                else:
                    path.append(path[-1])
                with self.assertRaises(ValueError):
                    state.read_at(self.block, data, self.replay)

    def test_require_reader_and_all_stored_observations(self):
        data = deepcopy(self.data)
        del data[state.READER]
        with self.assertRaises(ValueError):
            state.read_at(self.block, data, self.replay)
        data = deepcopy(self.data)
        del data[state.STREAM]["storage"][str(state.slot_for(self.replay[0][28]) + 4)]
        with self.assertRaisesRegex(ValueError, "different storage keys"):
            state.read_at(self.block, data, self.replay)

    def test_cannot_supply_a_different_valid_opening(self):
        roots, steps = self.replay
        with self.assertRaisesRegex(ValueError, "different committed block"):
            state.read_at(self.block, self.data, (roots, (*steps[:13], steps[5], *steps[14:])))
        with self.assertRaisesRegex(ValueError, "wrong branch"):
            state.read_at(self.block, self.data, (roots[::-1], steps))
