"""Native signature dispatch and offline verifier compatibility.

The altered release below is a test of selection, never a signed history.
"""

from dataclasses import replace
from unittest import TestCase

from .state_migration import (
    BLS, DAY, EPOCH, REFERENCE, SLOT_MS, T0_MS, Duties, Rule, Schedule, State, Verifier,
    continuation, example, plan, recheck,
)


def digest(n):
    return n.to_bytes(32, "big")


def checkpoint(schedule, slot, *, epoch=None, version=1):
    rule = schedule.at(slot)
    s = State(schedule.network, digest(50000 + slot), digest(60000 + slot),
              epoch if epoch is not None else slot // EPOCH, slot, slot - 1, T0_MS + slot * SLOT_MS,
              rule.number, rule.schedule_root, digest(70000 + rule.number), bytes(32), version)
    return s._replace(continuation=continuation(schedule.bootstrap, s))


class ReferenceTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release, cls.installed, cls.old, cls.new, cls.through = example()

    def resolve(self, **extra):
        params = dict(schedule=self.release, verifier=self.installed, accepted=self.old, target=self.new,
                      through_slot=self.through, proof_format=REFERENCE)
        return plan(**{**params, **extra})

    def test_two_published_states_one_verifier_version(self):
        request = self.resolve()
        self.assertEqual((self.old.height, self.new.height, self.new.slot, self.through), (24, 311, 312, 328))
        self.assertEqual((self.old.rule, self.new.rule), (1, 2))
        self.assertEqual((self.old.verifier_version, self.new.verifier_version), (1, 1))
        self.assertEqual(request.rules, self.release.rules[:2])
        self.assertTrue(all(rule.duties == BLS for rule in request.rules))
        # Compare both decoded states with the reference EVM delivery.
        self.assertEqual(self.old.continuation.hex(), "f212bae51d4444f7264c5b830771acf534d612222d5798b515fd84783b66d64b")
        self.assertEqual(self.new.continuation.hex(), "032d05416baa2070f18bd12ac1e12556dd3ef32236978a1466ede24320d0cfe6")

    def test_same_duties_do_not_allow_missing_handover_support(self):
        with self.assertRaisesRegex(ValueError, "unsupported rule transition"):
            self.resolve(verifier=replace(self.installed, transitions=frozenset()))

    def test_queued_update_rechecked_against_retired_verifier(self):
        request = self.resolve()
        for change in (dict(version=2), dict(proof_format="other"), dict(resume_versions=frozenset({2}))):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "incompatible verifier"):
                recheck(request, self.release, replace(self.installed, **change), self.old, self.new,
                        through_slot=self.through)

    def test_queued_update_requires_exact_states_and_history_boundary(self):
        request = self.resolve()
        self.assertEqual(recheck(request, self.release, self.installed, self.old, self.new,
                                 through_slot=self.through), request)
        for start, end, last in ((checkpoint(self.release, 32), self.new, self.through),
                                 (self.old, checkpoint(self.release, 304), self.through),
                                 (self.old, self.new._replace(height=310), self.through),
                                 (self.old, self.new, self.through + 1)):
            with self.subTest(start=start.height, end=end.height, last=last), self.assertRaisesRegex(
                ValueError, "changed update"
            ):
                recheck(request, self.release, self.installed, start, end, through_slot=last)

    def test_no_legacy_proof_fallback(self):
        for label in ("", "supplemental", "release-list", "account", "aggregate",
                      "transparent", "pairing-wrapper", "unknown"):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, "incompatible verifier"):
                self.resolve(proof_format=label)

    def test_wrong_anchor_or_metadata(self):
        with self.assertRaisesRegex(ValueError, "bootstrap"):
            self.resolve(verifier=replace(self.installed, bootstrap=digest(1)))
        for change in (dict(network=digest(1)), dict(block_root=digest(2)), dict(state_root=digest(3)),
                       dict(roster_root=digest(4)), dict(schedule_root=digest(5)), dict(epoch=38),
                       dict(rule=1), dict(verifier_version=True), dict(slot=311), dict(native_time_ms=1),
                       dict(continuation=digest(6))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.resolve(target=self.new._replace(**change))
        with self.assertRaisesRegex(ValueError, "continuation"):
            self.resolve(accepted=self.old._replace(continuation=digest(1)))

    def test_witness_cannot_stop_at_the_checkpoint_or_overrun_the_release(self):
        for witness in (312, 327, 18 * DAY):
            with self.subTest(slot=witness), self.assertRaises(ValueError):
                self.resolve(through_slot=witness)

    def test_no_regression_or_repeated_state(self):
        for target in (self.old, checkpoint(self.release, 16), self.new._replace(block_root=self.old.block_root)):
            with self.assertRaisesRegex(ValueError, "no advancement"):
                self.resolve(target=target._replace(continuation=continuation(self.release.bootstrap, target)))

    def test_checkpoint_outside_the_reference_gap_limit(self):
        with self.assertRaisesRegex(ValueError, "native clock"):
            self.resolve(target=checkpoint(self.release, 24, epoch=39))

    def test_vote_inclusion_bounds(self):
        request = self.resolve()
        self.assertEqual(request.vote_rules(287, 288), self.release.rules[:2])
        self.assertEqual(request.vote_rules(287, 295), self.release.rules[:2])
        for vote, block in ((0, 1), (1, 24), (289, 289), (287, 296), (327, 329)):
            with self.subTest(vote=vote, block=block), self.assertRaises(ValueError):
                request.vote_rules(vote, block)


class HypotheticalUpgradeTest(TestCase):
    def setUp(self):
        # No SHS signature or key exists in this synthetic table. A vote
        # upgrade deliberately leaves proposal and randomness on BLS.
        next_duties = Duties(BLS.proposal, "test-only/SHS-vote", BLS.randao)
        self.rules = (Rule(1, digest(10), BLS), Rule(2, digest(11), next_duties),
                      Rule(3, digest(12), next_duties))
        self.schedule = Schedule(digest(1), digest(2), self.rules)
        self.new = Verifier(digest(1), 2, "test-only/v2", frozenset({1, 2}), frozenset(self.rules),
                            frozenset({(1, 2), (2, 3)}))
        self.old = Verifier(digest(1), 1, REFERENCE, frozenset({1}), frozenset(self.rules[:1]), frozenset())

    def resolve(self, start, end, through, *, installed=None):
        installed = installed or self.new
        return plan(self.schedule, installed, start, end, through_slot=through,
                    proof_format=installed.proof_format)

    def test_confirmation_after_cutover_for_an_older_block(self):
        a = checkpoint(self.schedule, 24)
        e = checkpoint(self.schedule, 272)
        self.resolve(a, checkpoint(self.schedule, 264), 280, installed=self.old)
        with self.assertRaisesRegex(ValueError, "unsupported native rule"):
            self.resolve(a, e, 288, installed=self.old)
        # Native rule, checkpoint time and the signed state are unchanged.
        migrated = e._replace(verifier_version=2)
        self.assertEqual(self.resolve(a, migrated, 288).rules, self.rules[:2])

    def test_missing_first_slot_uses_the_actual_block_rule(self):
        a = checkpoint(self.schedule, 24)
        e = checkpoint(self.schedule, 287, epoch=36, version=2)
        self.assertEqual(e.rule, 1)
        self.assertEqual(self.resolve(a, e, 304).rules, self.rules[:2])
        with self.assertRaisesRegex(ValueError, "different network or native rule"):
            self.resolve(a, e._replace(rule=2, schedule_root=self.rules[1].schedule_root), 304)

    def test_inclusion_does_not_relabel_an_earlier_vote(self):
        job = self.resolve(checkpoint(self.schedule, 24), checkpoint(self.schedule, 312, version=2), 328)
        voted, included = job.vote_rules(287, 288)
        self.assertEqual(voted.duties.vote, BLS.vote)
        self.assertNotEqual(included.duties.vote, BLS.vote)
        self.assertEqual(included.duties.proposal, BLS.proposal)
        self.assertEqual(included.duties.randao, BLS.randao)
        self.assertEqual(job.vote_rules(288, 289), (included, included))

    def test_explicit_continuation_support_no_downgrade(self):
        a, e = checkpoint(self.schedule, 24, version=2), checkpoint(self.schedule, 56)
        with self.assertRaisesRegex(ValueError, "incompatible verifier"):
            self.resolve(a, e, 72, installed=replace(self.old, resume_versions=frozenset({1, 2})))
        with self.assertRaisesRegex(ValueError, "incompatible verifier"):
            self.resolve(a._replace(verifier_version=1), e._replace(verifier_version=2), 72,
                         installed=replace(self.new, resume_versions=frozenset({2})))

    def test_pending_votes_can_precede_the_accepted_checkpoint(self):
        e = checkpoint(self.schedule, 312, version=2)
        at_change = checkpoint(self.schedule, 288, version=2)
        pending = self.resolve(at_change, e, 328)
        self.assertEqual(pending.vote_rules(287, 289), self.rules[:2])
        retired = replace(self.new, rules=frozenset(self.rules[1:]))
        with self.assertRaisesRegex(ValueError, "unsupported native rule"):
            self.resolve(at_change, e, 328, installed=retired)
        past = self.resolve(checkpoint(self.schedule, 296, version=2), e, 328, installed=retired)
        self.assertEqual(past.rules, self.rules[1:2])

    def test_jump_cannot_hide_an_intermediate_rule(self):
        a, e = checkpoint(self.schedule, 24), checkpoint(self.schedule, 600, version=2)
        self.assertEqual(self.resolve(a, e, 616).rules, self.rules)
        for changed in (self.rules[1:] + self.rules[:1], self.rules[:1] + self.rules[2:]):
            with self.assertRaisesRegex(ValueError, "invalid schedule"):
                plan(replace(self.schedule, rules=changed), self.new, a, e,
                     through_slot=616, proof_format=self.new.proof_format)
        with self.assertRaisesRegex(ValueError, "unsupported native rule"):
            self.resolve(a, e, 616, installed=replace(self.new, rules=frozenset(self.rules[::2])))

    def test_relabeling_the_same_root_as_bls_is_not_supported(self):
        a, e = checkpoint(self.schedule, 24), checkpoint(self.schedule, 312, version=2)
        mislabeled = replace(self.rules[1], duties=BLS)
        with self.assertRaisesRegex(ValueError, "unsupported native rule"):
            self.resolve(a, e, 328, installed=replace(self.new, rules=frozenset({self.rules[0], mislabeled})))
