"""Check command binding and authority before requesting signature verification."""

from dataclasses import replace
from unittest import TestCase

from eth_hash.auto import keccak

from .account_policy import Account, Change, vectors

ZERO = bytes(32)


def word(i):
    return i.to_bytes(32, "big")


class AccountPolicyTests(TestCase):
    def setUp(self):
        self.start = Account(word(1), word(2), word(3), keccak(word(4)), keccak(word(5)))
        self.granted = replace(self.start, daily=word(6), revision=1)

    def test_digest_binds_authority_and_exact_account_state(self):
        changes = {"network": word(11), "identity": word(12), "seat": word(13), "root": word(14),
                   "control": word(15), "daily": word(16), "revision": 2}
        digest = self.granted.digest(Change.REPLACE_DAILY, word(7))
        self.assertNotEqual(self.granted.digest(Change.REPLACE_DAILY, word(8)), digest)
        for name, value in changes.items():
            other = replace(self.granted, **{name: value})
            with self.subTest(name=name):
                self.assertNotEqual(other.digest(Change.REPLACE_DAILY, word(7)), digest)
        for action in (Change.REPLACE_CONTROL, Change.REPLACE_ROOT):
            self.assertNotEqual(self.granted.digest(action, word(7)), digest)

    def test_cannot_regrant_or_reuse_retired_keys(self):
        rotated = replace(self.granted, daily=word(7), retired=frozenset([word(6)]))
        for action, target in [(Change.GRANT_DAILY, word(8)), (Change.REPLACE_DAILY, word(6)),
                               (Change.REPLACE_ROOT, word(6)), (Change.REPLACE_CONTROL, word(7)),
                               (Change.REPLACE_CONTROL, ZERO), (Change.REVOKE_CONTROL, word(6)),
                               (Change.REPLACE_DAILY, self.start.root), (17, word(8))]:
            with self.subTest(action=action, target=target), self.assertRaises(ValueError):
                rotated.digest(action, target)
        with self.assertRaises(ValueError):
            self.start.digest(Change.REPLACE_DAILY, word(10))
        with self.assertRaises(ValueError):
            replace(self.start, control=ZERO).digest(Change.REVOKE_CONTROL, ZERO)

    def test_control_cannot_grant_or_revoke_itself_or_rotate_the_root(self):
        for action, target in [(Change.REPLACE_CONTROL, word(9)), (Change.REVOKE_CONTROL, ZERO),
                               (Change.REPLACE_ROOT, word(9))]:
            msg = self.start.digest(action, target)
            record = dict(suite=vectors.SUITE, key=word(5).hex(), message=msg.hex())
            with self.subTest(action=action), self.assertRaisesRegex(ValueError, "wrong authority"):
                self.start.apply(action, target, record, None)

    def test_invalid_local_state(self):
        for fields in [dict(identity=ZERO), dict(seat=ZERO), dict(root=ZERO), dict(control=self.start.root),
                       dict(root=b"x"), dict(daily=self.start.control), dict(revision=True), dict(revision=2**64),
                       dict(retired={word(8)}), dict(retired=frozenset([self.start.root])),
                       dict(retired=frozenset([ZERO]))]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                replace(self.start, **fields)
