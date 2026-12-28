"""Only a complete, canonical replay may reach the SDK boundary."""

import unittest
from copy import deepcopy
from unittest.mock import patch

from ethproof import sepolia
from ethproof import sepolia_status as status
from research import status_snapshot as snapshot

from . import bench, replay


class NoApplication:
    @property
    def stdin(self):
        raise AssertionError("provisional or rejected input reached the SDK")


class OfflineChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capture = status._load()
        cls.reference = snapshot.replay(snapshot.CHECKPOINT)

    def test_two_paths_produce_the_original_authenticated_inputs(self):
        for prefetch in (False, True):
            files, ns, matched, start = replay._authenticate(
                snapshot.CHECKPOINT, prefetch
            )
            self.assertEqual(
                files,
                {
                    key: self.reference[key + ".json"].decode("ascii")
                    for key in replay.INPUTS
                },
            )
            self.assertEqual(
                matched - start,
                sum(
                    ns[k]
                    for k in (
                        "load",
                        "priorFinality",
                        "speculation",
                        "finalityAndMatch",
                    )
                ),
            )
            self.assertEqual(
                ns["postMatchEvidence"],
                sum(
                    ns[k]
                    for k in (
                        "headers",
                        "nativeAndEvents",
                        "transactionsAndReceipts",
                        "accountsAndStorage",
                    )
                ),
            )
            self.assertTrue(all(value >= 0 for value in ns.values()))

    def test_every_inclusion_and_account_is_reopened_under_the_authenticated_head(self):
        order = []

        def logged(name):
            original = getattr(status, name)

            def call(*args):
                order.append(name)
                return original(*args)

            return call

        with (
            patch.object(status, "_calls", logged("_calls")),
            patch.object(status, "_history", logged("_history")),
            patch.object(status, "_outcome", logged("_outcome")),
            patch.object(status, "_storage", logged("_storage")),
        ):
            replay._authenticate(snapshot.CHECKPOINT, True)
        self.assertEqual(
            order, ["_calls", "_outcome", "_history", "_calls", "_storage", "_storage"]
        )

    def test_reject_wrong_host_and_proof_before_handoff(self):
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            bench._sample(snapshot.HEAD, NoApplication(), True)
        with (
            patch.object(status, "AS_OF_SLOT", status.AS_OF_SLOT - 1),
            self.assertRaisesRegex(ValueError, "different deployment or capture"),
        ):
            bench._sample(snapshot.CHECKPOINT, NoApplication(), False)
        with (
            patch.object(status, "SOURCE_CODE", status.APP_CODE),
            self.assertRaisesRegex(ValueError, "different deployment or capture"),
        ):
            bench._sample(snapshot.CHECKPOINT, NoApplication(), True)

    def test_refuse_old_update_missing_parent_or_unrelated_storage(self):
        update, headers, paths = self.capture
        wrong = deepcopy(update)
        wrong["data"]["finality_branch"][0] = "0x" + 32 * "00"
        swapped = deepcopy(paths)
        swapped[13], swapped[14] = swapped[14], swapped[13]
        bad = [
            (sepolia._load()["finality_update"], headers, paths),
            (wrong, headers, paths),
            (update, [headers[1], *headers[1:]], paths),
            (update, [headers[0], headers[2], *headers[2:]], paths),
            (update, headers[:-1], paths),
            (update, headers, paths[:-1]),
            (update, headers, [paths[3], *paths[1:]]),
            (update, headers, swapped),
        ]
        for index, data in enumerate(bad):
            for prefetch in (True, False):
                with (
                    self.subTest(index=index, prefetch=prefetch),
                    patch.object(status, "_load", return_value=data),
                    self.assertRaises(ValueError),
                ):
                    bench._sample(snapshot.CHECKPOINT, NoApplication(), prefetch)

    def test_candidate_hash_and_payloads_must_match_after_canonical_recheck(self):
        _, headers, paths = self.capture
        head, payloads, result = replay._speculate(headers, paths)
        for cache in ((bytes(32), payloads, result), (head, payloads[::-1], result)):
            with (
                patch.object(replay, "_speculate", return_value=cache),
                self.assertRaisesRegex(ValueError, "different candidate"),
            ):
                bench._sample(snapshot.CHECKPOINT, NoApplication(), True)

    def test_stale_refusal_is_required_and_budget_is_hypothetical(self):
        for answer in (
            b'{"ready":true}',
            b'{"ready":false}',
            b'{"stage":"advisory"}',
            b"",
        ):
            with self.assertRaisesRegex(ValueError, "different historical SDK reply"):
                bench._stale(answer)
        self.assertEqual((bench.OBSERVED_MS, bench.SCENARIO_MS), (23398, 18257))
        sample = bench.summary([{"step": i * 1_000_000} for i in range(1, 21)])
        self.assertEqual(
            sample["step"], {"min": 1, "median": 10.5, "p95": 19, "max": 20}
        )
