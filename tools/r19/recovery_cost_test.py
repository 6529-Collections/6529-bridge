"""Check event attribution independently of the local transaction sender."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from . import recovery_cost as audit


class RecoveryCost(TestCase):
    def setUp(self):
        self.record = dict(height=264, seenAtHeight=280)
        self.tag = b"\x21" * 32
        self.next = b"\x23" * 32
        self.a = "0x" + "a1" * 32
        self.parent = "0x" + "a2" * 32
        self.t = "0x" + "a3" * 32
        self.row = dict(epoch=33, day=20746, root=self.a, state=b"", timeMs=21, height=264)
        rows = {264: self.row, 279: dict(root=self.parent), 280: dict(height=280, root=self.t)}
        self.b = SimpleNamespace(row=rows.__getitem__, lists={20746: dict(w=6, x=6, f=0)})
        self.tx = dict(transactionHash="T", blockHash="B", logs=[])
        self.log(audit.REALIZED, [33, self.a], [self.parent, self.t])
        self.log(audit.JUSTIFIED, [35, self.t], [5, 6, 6, 0])
        self.log(audit.AUTHORIZED, [20747, self.next, self.a], [])
        self.log(audit.PREPARED, [self.tag, 20747, self.a], [self.next])

    def log(self, topic, keys, values):
        def encode(k):
            if isinstance(k, int):
                return audit.hx(audit.word(k))
            return audit.hx(k) if isinstance(k, bytes) else k

        self.tx["logs"].append(dict(
            address=audit.SEE, transactionHash="T", blockHash="B", removed=False,
            logIndex=hex(len(self.tx["logs"])), topics=[topic, *map(encode, keys)],
            data="0x" + "".join(encode(v)[2:] for v in values),
        ))

    def verify(self, preparing=True):
        with patch.object(audit.wire, "state", return_value=[0] * 12 + [self.next]):
            return audit.verify_logs(self.b, self.tx, self.record, preparing, self.tag)

    def test_exact_step_and_distinct_publication(self):
        self.assertEqual(self.verify(), (5, 6, 6, 0))
        with self.assertRaisesRegex(ValueError, "wrong event order"):
            self.verify(False)
        self.tx["logs"].pop()
        self.row["stateCommitment"] = self.t
        self.log(audit.ADVANCED, [self.a, 264], [self.t, 21])
        self.assertEqual(self.verify(False), (5, 6, 6, 0))
        with self.assertRaisesRegex(ValueError, "wrong event order"):
            self.verify()

    def test_threshold_equality_does_not_justify(self):
        self.tx["logs"][1]["data"] = "0x" + audit.word(4).hex() + self.tx["logs"][1]["data"][66:]
        with self.assertRaisesRegex(ValueError, "wrong native weight"):
            self.verify()

    def test_disconnected_event_and_scope(self):
        self.tx["logs"][0]["removed"] = True
        with self.assertRaisesRegex(ValueError, "disconnected"):
            self.verify()
        self.tx["logs"][0]["removed"] = False
        self.tag = b"\x42" * 32
        with self.assertRaisesRegex(ValueError, "incorrect preparation"):
            self.verify()

    def test_replay_and_unordered_route(self):
        for labels in ([], [2, 2], [3, 2], list(range(19))):
            with self.assertRaisesRegex(ValueError, "choose increasing"):
                audit.run(None, 0, labels, None)
        with self.assertRaisesRegex(ValueError, "restart"):
            audit.run(None, 0, [2], None, restart=1)
