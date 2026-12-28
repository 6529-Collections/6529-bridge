"""Local validator agreement and recovery checks. No Ethereum or wallet access."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from .recovery import agreement, reconcile, supervise, timely


class RecoveryTest(TestCase):
    def setUp(self):
        self.calls = [{"data": f"data-{i}", "label": f"batch-{i}"} for i in range(3)]
        self.journal = [
            dict(hash="a", nonce=4, call=self.calls[0], blockHash="block10"),
            dict(hash="b", nonce=5, call=self.calls[1]),
        ]
        self.receipts = {
            item["hash"]: dict(hash=item["hash"], nonce=item["nonce"], status=1, input=item["call"]["data"],
                               block=10 + i, blockHash=f"block{10 + i}")
            for i, item in enumerate(self.journal)
        }

    def remaining(self):
        return list(reconcile(iter(self.calls), self.journal, self.receipts.get, lambda n: f"block{n}"))

    def test_transaction_mined_while_worker_down(self):
        self.assertEqual(self.remaining(), self.calls[2:])

    def test_pending_stops_without_duplicate(self):
        self.receipts.pop("b")
        with self.assertRaises(TimeoutError):
            self.remaining()

    def test_expired_checkpoint_does_not_block_fresh_successor(self):
        def pair(slot, scheduled):
            return [dict(target="replay", slot=slot, finalizedRoot=str(slot), data=f"batch-{slot}"),
                    dict(target="demo", slot=slot, root=str(slot), scheduledAt=scheduled, data=f"proof-{slot}")]

        calls = pair(444, 100) + pair(468, 292) + pair(478, 372)
        times = {444: 280, 468: 476, 478: 530}
        skipped = []

        def actions():
            return timely(calls, lambda batch: times[batch["slot"]], lambda c, t: skipped.append((c["slot"], t)))

        self.assertEqual(list(actions()), calls[:3] + calls[4:])
        self.assertEqual(skipped, [(468, 476)])
        # Restart after the expired score and the next batch. Only its proof is due.
        journal = [dict(hash=str(i), nonce=i, call=c) for i, c in enumerate(list(actions())[:4])]

        def lookup(tx):
            return dict(hash=tx, nonce=int(tx), status=1, input=journal[int(tx)]["call"]["data"],
                        block=1, blockHash="ok")

        self.assertEqual(list(reconcile(actions(), journal, lookup, lambda _: "ok")), calls[-1:])
        for missing in (None, 99):
            times[444] = missing
            with self.assertRaises(ValueError):
                list(actions())
        times[444] = 280
        calls[1]["root"] = "different"
        with self.assertRaises(ValueError):
            list(actions())

    def test_ambiguous_history_never_skips_a_step(self):
        for key, wrong in [("status", 0), ("nonce", 7), ("hash", "x"), ("blockHash", "other"), ("input", "other")]:
            with self.subTest(key=key):
                original = self.receipts["b"][key]
                self.receipts["b"][key] = wrong
                with self.assertRaises(ValueError):
                    self.remaining()
                self.receipts["b"][key] = original
        self.journal[1]["call"] = self.calls[2]
        with self.assertRaisesRegex(ValueError, "source input"):
            self.remaining()

    def test_duplicate_and_missing_nonce(self):
        self.journal[1]["hash"] = "a"
        with self.assertRaisesRegex(ValueError, "Discontinuous"):
            self.remaining()
        self.journal[1].update(hash="b", nonce=6)
        with self.assertRaisesRegex(ValueError, "Discontinuous"):
            self.remaining()

    def test_restart_budget_and_fatal_errors(self):
        exits = iter([75, 75, 0])
        restarts = []
        self.assertEqual(supervise(lambda: next(exits), restarts.append), 2)
        self.assertEqual(restarts, [1, 2])
        with self.assertRaisesRegex(RuntimeError, "after 0 restarts"):
            supervise(lambda: 1, restarts.append)
        with self.assertRaisesRegex(RuntimeError, "after 2 restarts"):
            supervise(lambda: 75, restarts.append, 2)

    def test_six_distinct_processes_must_agree(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            shared = dict(slot=433, height=9, root="head", finalizedRoot="root")
            row = dict(shared, votes=[dict(keyIndices=[1, 2, 3])], header="00" * 88 + "02" * 32)
            for i in range(6):
                path = directory / f"node-{i}-433.json"
                node = dict(shared, pid=i + 10, keyId=f"{i:02x}" * 32, node=i, proposal=i == 2,
                            vote=i < 3, voteSlot=432 if i < 3 else None)
                if i == 5:
                    with self.assertRaises(TimeoutError):
                        agreement(directory, row, 0)
                path.write_text(json.dumps(node))
            self.assertEqual(len(agreement(directory, row, 0)), 6)
            for changed in (dict(pid=10), dict(keyId="01" * 32), dict(proposal=True), dict(vote=True),
                            dict(voteSlot=432), dict(root="fork")):
                path.write_text(json.dumps({**node, **changed}))
                with self.assertRaises(ValueError):
                    agreement(directory, row, 0)
