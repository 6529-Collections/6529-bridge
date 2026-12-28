"""Real Gloas updates and fail-closed handover checks, offline."""

from copy import deepcopy
import gzip
import json
import unittest

from . import sepolia
from . import sepolia_rotation as rotation
from .beacon import PERIOD, committee


def apply(store, update):
    return rotation.advance(store, update, current_slot=sepolia.AS_OF_SLOT)


class RotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proof = rotation._load()
        cls.first, cls.second = cls.proof['updates']
        cls.historical = sepolia._load()
        cls.start = rotation._bootstrap(cls.proof['bootstrap'])
        cls.prepared = apply(cls.start, cls.first)
        cls.rotated = apply(cls.prepared, cls.second)

    def test_checkpoint_observations(self):
        # The verifier has no dependency on these two public observations.
        with gzip.open(rotation.FIXTURES / 'checkpoint-11845632.json.gz') as source:
            capture = json.load(source)
        header, execution = capture['publicnode'], capture['tenderly']
        self.assertTrue(header['finalized'] and header['data']['canonical'])
        self.assertFalse(header['execution_optimistic'])
        self.assertEqual(header['data']['header']['message'],
                         self.proof['bootstrap']['data']['header']['beacon'])
        self.assertEqual(header['data']['root'], '0x' + rotation.START_ROOT.hex())
        self.assertEqual(execution['parentBeaconBlockRoot'], header['data']['root'])
        self.assertEqual(int(execution['number'], 16), 12_384_902)
        self.assertEqual(int(execution['slotNumber'], 16), 11_845_634)

    def test_handover(self):
        self.assertEqual(self.start.period, 1446)
        self.assertIsNone(self.start.next_keys)
        self.assertEqual(self.prepared.head, self.start.head)
        self.assertEqual(self.prepared.current_keys, self.start.current_keys)
        self.assertEqual(self.rotated.period, 1447)
        self.assertEqual(self.rotated.head.slot, 11_854_400)
        self.assertEqual(self.rotated.current_keys, self.prepared.next_keys)
        self.assertIsNotNone(self.rotated.next_keys)
        direct = self.historical['bootstrap']['data']['current_sync_committee']
        self.assertEqual(self.rotated.current_keys, committee(direct)[0])
        for update in (self.first, self.second):
            bits = update['data']['sync_aggregate']['sync_committee_bits']
            self.assertEqual(int(bits, 16).bit_count(), 478)
        state, block = rotation.replay()
        self.assertEqual(state.next_keys, self.rotated.next_keys)
        self.assertEqual(block, sepolia.finalized_block())

    def test_finality_only_consumes_previously_authenticated_keys(self):
        finality = self.historical['finality_update']
        state = apply(self.prepared, finality)
        self.assertEqual(state.head.slot, 11_858_144)
        self.assertEqual(state.current_keys, self.prepared.next_keys)
        self.assertIsNone(state.next_keys)
        self.assertEqual(state.head, rotation.replay()[0].head)

    def _retains(self, state, envelope, error, *, clock=sepolia.AS_OF_SLOT):
        saved = deepcopy(state)
        with self.assertRaisesRegex(ValueError, error):
            rotation.advance(state, envelope, current_slot=clock)
        self.assertEqual(state, saved)

    def test_missing_committee_evidence(self):
        self._retains(self.start, self.second, 'missing committee transition')
        self._retains(self.start, self.historical['finality_update'], 'missing committee')
        missing = deepcopy(self.first)
        del missing['data']['next_sync_committee_branch']
        self._retains(self.start, missing, 'unexpected fields')
        del missing['data']['next_sync_committee']
        self._retains(self.start, missing, 'no progress')

    def test_rejected_commitments(self):
        for path, reason in [
            (('next_sync_committee', 'pubkeys', 2), 'next committee branch'),
            (('next_sync_committee_branch', 3), 'next committee branch'),
            (('finality_branch', 1), 'finality branch'),
            (('finalized_header', 'execution_branch', 0), 'execution hash branch'),
            (('sync_aggregate', 'sync_committee_bits'), 'invalid signature'),
        ]:
            update = deepcopy(self.second)
            value = update['data']
            for key in path[:-1]:
                value = value[key]
            old = value[path[-1]]
            value[path[-1]] = old[:-1] + ('1' if old[-1] == '0' else '0')
            with self.subTest(path=path):
                self._retains(self.prepared, update, reason)
        weak = deepcopy(self.second)
        weak['data']['sync_aggregate']['sync_committee_bits'] = '0x' + '00' * 64
        self._retains(self.prepared, weak, 'insufficient participation')

    def test_replay_regression_and_conflict(self):
        self._retains(self.prepared, self.first, 'no progress')
        self._retains(self.rotated, self.first, 'slot order')
        conflict = deepcopy(self.first)
        conflict['data']['finalized_header']['beacon']['parent_root'] = '0x' + '00' * 32
        self._retains(self.start, conflict, 'conflicting finality')
        invalid = deepcopy(self.proof['bootstrap'])
        invalid['data']['header']['beacon']['parent_root'] = '0x' + '00' * 32
        with self.assertRaisesRegex(ValueError, 'untrusted bootstrap'):
            rotation._bootstrap(invalid)

    def test_unknown_or_unsupported_evidence(self):
        state, _ = rotation.replay()
        unknown = dict(self.second, version='unknown')
        self._retains(self.prepared, unknown, 'unexpected fork')
        self._retains(state, unknown, 'unexpected fork', clock=1448 * PERIOD + 100)
        self._retains(state, self.second, 'unsupported clock', clock=rotation.END_SLOT)
        self._retains(self.prepared, self.second, 'slot order', clock=11_854_465)
        optimistic = deepcopy(self.second)
        del optimistic['data']['finality_branch']
        del optimistic['data']['finalized_header']
        self._retains(self.prepared, optimistic, 'unexpected fields')
        boundary = deepcopy(self.first)
        boundary['data']['signature_slot'] = str(1447 * PERIOD)
        self._retains(self.start, boundary, 'unsupported boundary update')

    def test_past_evidence_cannot_establish_future_period(self):
        with self.assertRaisesRegex(ValueError, 'no progress'):
            rotation.verify_period_1448(self.historical['finality_update'],
                                        self.historical['execution_header'],
                                        current_slot=1448 * PERIOD + 100)


if __name__ == '__main__':
    unittest.main()
