"""Offline compatibility checks for the eight-slot native reference bridge.

A plan identifies the native rules a verifier must understand. It cannot
authenticate a block, authorize an upgrade, install keys or advance state.
Supply the release and implementation from independent pins, never a relay.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import NamedTuple

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, uint
from . import native_relay
from .native_fixture import FIRST, TYPES

EPOCH = 8
DAY = 288
T0_MS = 20746 * 86400000
SLOT_MS = 300000
REFERENCE = "NativeRelay/Frame.v1"
FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/r19/native-votes.abi"


class Duties(NamedTuple):
    proposal: str
    vote: str
    randao: str


BLS = Duties("6529.ChainProposal.v1/BLS12-381", "6529.ChainVote.v1/BLS12-381", "6529.ChainRandao.v1/BLS12-381")


@dataclass(frozen=True)
class Rule:
    number: int
    schedule_root: bytes
    duties: Duties


@dataclass(frozen=True)
class Schedule:
    """The fixed devnet geometry has one rule per day, including empty slots."""

    bootstrap: bytes
    network: bytes
    rules: tuple[Rule, ...]

    def at(self, slot):
        index = uint(slot) // DAY
        check(index < len(self.rules), "outside pinned release")
        return self.rules[index]


@dataclass(frozen=True)
class Verifier:
    """Reviewed capabilities of one pinned implementation, separate from native policy."""

    bootstrap: bytes
    version: int
    proof_format: str
    resume_versions: frozenset[int]
    rules: frozenset[Rule]
    transitions: frozenset[tuple[int, int]]


class State(NamedTuple):
    """IStateBridge.FinalizedState in ABI order."""

    network: bytes
    block_root: bytes
    state_root: bytes
    epoch: int
    slot: int
    height: int
    native_time_ms: int
    rule: int
    schedule_root: bytes
    roster_root: bytes
    continuation: bytes
    verifier_version: int


@dataclass(frozen=True)
class Plan:
    accepted: State
    target: State
    through_slot: int
    proof_format: str
    rules: tuple[Rule, ...]

    def vote_rules(self, vote_slot, inclusion_slot):
        """A prior epoch's vote may enter after the rule boundary."""
        check(self.accepted.slot < uint(inclusion_slot) <= self.through_slot, "outside update")
        check(0 < uint(vote_slot) < inclusion_slot and vote_slot // EPOCH + 2 > inclusion_slot // EPOCH,
              "outside vote window")
        first = self.rules[0].number
        return tuple(self.rules[slot // DAY + 1 - first] for slot in (vote_slot, inclusion_slot))


def _root(value):
    check(type(value) is bytes and len(value) == 32 and any(value), "expected nonzero root")
    return value


def continuation(bootstrap, state):
    """Identifier only. The reference verifier still needs the native vote state."""
    return keccak(encode(["bytes32", "bytes32", "bytes32", "uint64", "bytes32", "bytes32"],
                         [bootstrap, state.block_root, state.state_root, state.epoch,
                          state.roster_root, state.schedule_root]))


def _check_state(schedule, state):
    for root in (state.block_root, state.state_root, state.roster_root, state.continuation):
        _root(root)
    rule = schedule.at(state.slot)
    check(_root(state.network) == schedule.network and _root(state.schedule_root) == rule.schedule_root
          and uint(state.rule, 32) == rule.number, "different network or native rule")
    check(0 < uint(state.height) <= state.slot and 0 <= uint(state.epoch) * EPOCH - state.slot < DAY and
          uint(state.native_time_ms) == T0_MS + state.slot * SLOT_MS, "different native clock")
    check(uint(state.verifier_version, 32) > 0 and state.continuation == continuation(schedule.bootstrap, state),
          "different continuation")


def plan(schedule, verifier, accepted, target, *, through_slot, proof_format):
    """Recompute at delivery from the current pins and the exact accepted state.

    Both endpoints use the reference continuation layout. The through slot
    is the end of the confirming history, which can be later than the target.
    Only native verification can establish which history actually finalizes it.
    """
    check(_root(schedule.bootstrap) == _root(verifier.bootstrap), "wrong bootstrap")
    _root(schedule.network)
    check(0 < len(schedule.rules) <= 18, "bad release length")
    check(all(uint(r.number, 32) == i and _root(r.schedule_root)
              for i, r in enumerate(schedule.rules, 1)) and
          len({r.schedule_root for r in schedule.rules}) == len(schedule.rules), "invalid schedule")
    _check_state(schedule, accepted)
    _check_state(schedule, target)
    check(0 < target.height - accepted.height <= target.slot - accepted.slot and target.epoch > accepted.epoch
          and target.block_root != accepted.block_root, "no advancement")
    check(all(0 < uint(v, 32) <= uint(verifier.version, 32) for v in verifier.resume_versions)
          and accepted.verifier_version in verifier.resume_versions
          and target.verifier_version == uint(verifier.version, 32)
          and type(proof_format) is str and proof_format and proof_format == verifier.proof_format,
          "incompatible verifier or proof format")
    # The earliest native finalization step is two epoch starts after
    # the checkpoint. Later finality can require more history.
    check(uint(through_slot) // EPOCH >= target.epoch + 2, "missing confirming history")
    # The first included vote after A may use the previous epoch's keys.
    # Cover every possible rule through the confirming slot, even across
    # missed blocks. Iterate over scheduled changes, not produced blocks.
    earliest = max(0, ((accepted.slot + 1) // EPOCH - 1) * EPOCH)
    first, last = schedule.at(earliest), schedule.at(through_slot)
    needed = schedule.rules[first.number - 1:last.number]
    check(all(r in verifier.rules for r in needed), "unsupported native rule")
    check(all((a.number, b.number) in verifier.transitions for a, b in zip(needed, needed[1:])),
          "unsupported rule transition")
    return Plan(accepted, target, through_slot, proof_format, needed)


def recheck(queued, schedule, verifier, accepted, target, *, through_slot):
    """Compare with fresh observations. Never silently move a job to a new parent."""
    current = plan(schedule, verifier, accepted, target, through_slot=through_slot,
                   proof_format=queued.proof_format)
    check(current == queued, "changed update")
    return current


def reference(initial):
    """Only this independently pinned test bootstrap is supported here."""
    check(native_relay.pin(initial) == FIRST, "unknown test bootstrap")
    rules = tuple(Rule(i, root, BLS) for i, root in enumerate(initial[4], 1))
    schedule = Schedule(FIRST, initial[-1][0], rules)
    verifier = Verifier(FIRST, 1, REFERENCE, frozenset({1}), frozenset(rules),
                        frozenset((i, i + 1) for i in range(1, len(rules))))
    return schedule, verifier


def example():
    """Rebuild the two metadata tuples exercised by ReferenceBridge.t.sol."""
    data = FIXTURE.read_bytes()
    check(sha256(data).hexdigest() == "b8fbc7a668416ce7a44808b53bbcc96b32b85e11ba142556dc62dabb2e4077e2",
          "different reference fixture")
    initial, _, _, frames, proofs = decode(TYPES, data)
    schedule, verifier = reference(initial)
    # Height 287 has a single context and a single vote. Check these
    # fixed offsets only on the byte-for-byte pinned regression fixture.
    signed = frames[286][0]
    body = signed[len(signed) - int.from_bytes(signed[316:320], "big"):]
    check(int.from_bytes(signed[44:52], "big") == DAY
          and body[:18] == bytes.fromhex("41020001 00000002 0001 00000001 00000080")
          and body[146:156] == bytes.fromhex("0003 00000001 00000100")
          and int.from_bytes(body[156:164], "big") == DAY - 1, "missing cross-day vote")

    def point(height, epoch, opening):
        signed, fields, *_ = frames[height - 1]
        slot = int.from_bytes(signed[44:52], "big")
        check(fields[2] == height and fields[4] == slot // EPOCH, "wrong fixture block")
        state = keccak(encode(["bytes32", native_relay.STATE], [keccak(b"6529.State.v2"), fields]))
        header_fields = proofs[opening][1][0][6:38]
        block = keccak(encode(["bytes32", "uint16", "bytes32", "bytes32"],
                             [keccak(b"6529.BlockRoot.v1"), 1, state, header_fields]))
        item = State(fields[0], block, state, epoch, slot, height, fields[3], fields[1],
                     fields[-1], fields[11], bytes(32), verifier.version)
        return item._replace(continuation=continuation(FIRST, item))

    return schedule, verifier, point(24, 3, 0), point(311, 39, 3), int.from_bytes(frames[-1][0][44:52], "big")


if __name__ == "__main__":
    release, installation, start, end, through = example()
    job = plan(release, installation, start, end, through_slot=through, proof_format=REFERENCE)
    print(json.dumps(dict(accepted=start.height, target=end.height, throughSlot=through,
                          verifier=end.verifier_version, format=job.proof_format,
                          nativeRules=[r.number for r in job.rules],
                          vote287IncludedAt288=[r.number for r in job.vote_rules(287, 288)],
                          duties=job.rules[-1].duties._asdict(), scope="compatibility only"), indent=2))
