"""Offline test of account recovery next to the daily signature lab.

The starting account, enrollment and seat assignment are trusted test inputs.
No key registration, release, block, asset or wallet operation is performed.
"""

import argparse
from dataclasses import dataclass, replace
from enum import IntEnum
from pathlib import Path
from tempfile import TemporaryDirectory

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from . import account_vectors as vectors, daily_sync
from .sepolia import raw
from .sync_signer import TrialSigner, reference

DOMAIN = keccak(b"6529.Local.AccountRecovery.SLH-DSA-SHAKE-128s.v1")


class Change(IntEnum):
    GRANT_DAILY = 1
    REPLACE_DAILY = 2
    REPLACE_CONTROL = 3
    REPLACE_ROOT = 4
    REVOKE_CONTROL = 5


@dataclass(frozen=True)
class Account:
    network: bytes
    identity: bytes
    seat: bytes
    root: bytes
    control: bytes
    daily: bytes = bytes(32)
    revision: int = 0
    retired: frozenset[bytes] = frozenset()

    def __post_init__(self):
        for value in (self.network, self.identity, self.seat, self.root, self.control, self.daily):
            check(type(value) is bytes and len(value) == 32, "wrong field width")
        check(all(map(any, (self.network, self.identity, self.seat, self.root))), "missing binding")
        check(type(self.retired) is frozenset
              and all(type(k) is bytes and len(k) == 32 and any(k) for k in self.retired), "bad retirement list")
        active = [v for v in (self.root, self.control, self.daily) if any(v)]
        check(len(set(active)) == len(active) and self.retired.isdisjoint(active), "duplicate or retired key")
        check(type(self.revision) is int and 0 <= self.revision < 2**64, "revision")

    def digest(self, change, target):
        check(isinstance(change, Change), "unknown action")
        check(type(target) is bytes and len(target) == 32, "missing target")
        if change == Change.REVOKE_CONTROL:
            check(any(self.control) and not any(target), "invalid revocation")
        else:
            check(any(target), "missing target")
            check(target not in (self.root, self.control, self.daily)
                  and target not in self.retired, "unchanged or retired")
        if change in (Change.GRANT_DAILY, Change.REPLACE_DAILY):
            check(any(self.daily) == (change == Change.REPLACE_DAILY), "wrong daily action")
        return keccak(encode(["bytes32"] * 7 + ["uint64", "uint8", "bytes32"],
                             [DOMAIN, self.network, self.identity, self.seat, self.root, self.control,
                              self.daily, self.revision, int(change), target]))

    def apply(self, change, target, record, verifier):
        digest = self.digest(change, target)
        check(record["suite"] == vectors.SUITE and record["message"] == digest.hex(), "wrong command")
        actor = keccak(bytes.fromhex(record["key"]))
        allowed = {self.root}
        if any(self.control) and change in (Change.GRANT_DAILY, Change.REPLACE_DAILY):
            allowed.add(self.control)
        check(actor in allowed, "wrong authority")
        vectors.verify([record], verifier)
        field = {Change.REPLACE_CONTROL: "control", Change.REVOKE_CONTROL: "control",
                 Change.REPLACE_ROOT: "root"}.get(change, "daily")
        old = getattr(self, field)
        retired = self.retired | {old} if any(old) else self.retired
        return replace(self, revision=self.revision + 1, retired=retired, **{field: target})

    def renew(self, xmss, evidence, anchor):
        # This fixed six-day fixture includes the six signatures on the
        # successor set and three days signed by the successors. No generic
        # caller-supplied flag stands in for the verification.
        network, ids, first, second, *_ = decode(daily_sync.TYPES, evidence)
        check(network == self.network and self.seat in ids, "different seat")
        i = ids.index(self.seat)
        check(keccak(first[i]) == self.daily, "wrong key lineage")
        daily_sync.verify(xmss, evidence, anchor)
        return replace(self, daily=keccak(second[i]), revision=self.revision + 1,
                       retired=self.retired | {self.daily})


def run(xmss, verifier, data, anchor):
    network, ids, first, second, *_ = decode(daily_sync.TYPES, data)
    def key(label):
        return keccak(vectors.public_key("test " + label))

    identity = keccak(b"offline account")
    current = Account(network, identity, ids[0], key("root"), key("control"))

    def issue(account, label, change, target):
        return vectors.vector("test " + label, account.digest(change, target))

    grant = issue(current, "control", Change.GRANT_DAILY, keccak(first[0]))
    initial = current.apply(Change.GRANT_DAILY, keccak(first[0]), grant, verifier)
    renewed = initial.renew(xmss, data, anchor)
    check(renewed.daily == keccak(second[0]), "wrong successor")
    # A fresh, separate daily key for the replacement commitment. Retire the
    # test machine immediately. This operation proves permission to replace
    # the key. It does not prove its owner can make the next scheduled vote.
    with TemporaryDirectory() as workdir:
        spare = TrialSigner(xmss, 0, 3, workdir)
        try:
            replacement = keccak(spare.public_key)
        finally:
            spare.close()
    queued = issue(renewed, "control", Change.REPLACE_DAILY, replacement)
    revoke = issue(renewed, "root", Change.REVOKE_CONTROL, bytes(32))
    revoked = renewed.apply(Change.REVOKE_CONTROL, bytes(32), revoke, verifier)
    rotate = issue(revoked, "root", Change.REPLACE_CONTROL, key("next control"))
    rotated = revoked.apply(Change.REPLACE_CONTROL, key("next control"), rotate, verifier)
    fresh = issue(rotated, "next control", Change.REPLACE_DAILY, replacement)
    recovered = rotated.apply(Change.REPLACE_DAILY, replacement, fresh, verifier)
    root_change = issue(recovered, "root", Change.REPLACE_ROOT, key("next root"))
    final = recovered.apply(Change.REPLACE_ROOT, key("next root"), root_change, verifier)

    def refused(action):
        try:
            action()
        except ValueError:
            return
        raise ValueError("unexpected acceptance")

    refused(lambda: rotated.apply(Change.REPLACE_DAILY, replacement, queued, verifier))
    stale = issue(revoked, "control", Change.REPLACE_DAILY, replacement)
    refused(lambda: revoked.apply(Change.REPLACE_DAILY, replacement, stale, verifier))
    refused(lambda: final.renew(xmss, data, anchor))
    refused(lambda: final.digest(Change.REPLACE_DAILY, initial.daily))
    refused(lambda: final.apply(Change.REPLACE_ROOT, key("next root"), root_change, verifier))
    refused(lambda: replace(current, network=keccak(b"other")).apply(Change.GRANT_DAILY, initial.daily, grant, verifier))
    wrong_role = issue(renewed, "control", Change.REPLACE_CONTROL, key("next control"))
    refused(lambda: renewed.apply(Change.REPLACE_CONTROL, key("next control"), wrong_role, verifier))
    wrong_signature = dict(rotate, signature=queued["signature"])
    refused(lambda: revoked.apply(Change.REPLACE_CONTROL, key("next control"), wrong_signature, verifier))
    return final


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("signer", type=Path)
    parser.add_argument("verifier", type=Path)
    parser.add_argument("anchor")
    args = parser.parse_args()
    state = run(reference(args.signer), args.verifier, daily_sync.FIXTURE.read_bytes(), raw(args.anchor))
    print("Verified the account rehearsal through revision", state.revision, "with", len(state.retired), "retired keys")
