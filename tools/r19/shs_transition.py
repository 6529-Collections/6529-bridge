"""Offline handover of native evidence, without a new wire format.

Supply independently authenticated native inputs. Signature checks use
pyblst or a separately pinned leanXMSS verifier. This module makes no
finality decision and changes no live signing or verification path.
"""

from dataclasses import dataclass
from typing import NamedTuple

from eth_abi import encode
from eth_hash.auto import keccak
from pyblst import BlstP1Element as P1, BlstP2Element as P2, final_verify, miller_loop

from ethproof.beacon import DST, G1, decode_key
from reader.codec import check, uint
from .state_migration import DAY, EPOCH, SLOT_MS, T0_MS, reference

DAY_MS = 86400000
CHAIN_1 = bytes.fromhex("f2da16732d8b1807cf341522824d9942be9c3d21def66ac1ee79610191c7dedf")


class Format(NamedTuple):
    public_key: str
    signature: str
    domain: bytes
    clock: str


def _bls(domain, clock):
    return Format("BLS12-381/G1-compressed-48", "BLS12-381/G2-compressed-96", domain, clock)


class Roles(NamedTuple):
    proposal: Format
    vote: Format
    randao: Format


RELEASED = Roles(_bls(b"6529.ChainProposal.v1", "slot"),
                 _bls(b"6529.ChainVote.v1", "slot"),
                 _bls(b"6529.ChainRandao.v1", "epoch"))
SHS = Roles(*(f._replace(public_key="leanXMSS-40", signature="leanXMSS-2264") for f in RELEASED))
ROLE_ID = {"vote": 1, "proposal": 2, "randao": 3}


class Era(NamedTuple):
    rule: int
    root: bytes
    first_slot: int
    inclusion_epochs: int


class Block(NamedTuple):
    bootstrap: bytes
    network: bytes
    slot: int
    rule: int
    schedule_root: bytes


class Duty(NamedTuple):
    bootstrap: bytes
    network: bytes
    rule: int
    schedule_root: bytes
    role: str
    slot: int
    epoch: int
    format: Format
    config_pin: bytes | None

    @property
    def signing_time(self):
        return self.slot if self.format.clock == "slot" else self.epoch


def _root(value):
    return type(value) is bytes and len(value) == 32 and any(value)


def _hash(tag, types, values):
    return keccak(encode(["bytes32", *types], [keccak(tag), *values]))


class Binding(NamedTuple):
    network: bytes
    activation: bytes
    full_schedule: bytes
    cutover: int
    domain_version: int
    suite_id: int

    def commitment(self):
        check(all(_root(x) for x in self[:3]) and self.network != CHAIN_1 and uint(self.cutover)
              and uint(self.domain_version, 16) == uint(self.suite_id, 16) == 1, "unsupported test configuration")
        return _hash(b"6529.NativeShsConfig.v1", ["bytes32"] * 3 + ["uint64", "uint16", "uint16"], self)


@dataclass(frozen=True)
class Pins:
    """Independently checked native schedule with a constant clock."""

    bootstrap: bytes
    network: bytes
    activation: bytes
    genesis_ms: int
    slot_ms: int
    slots_per_epoch: int
    eras: tuple[Era, ...]
    end_slot: int
    binding: Binding | None = None
    config_pin: bytes | None = None

    def __post_init__(self):
        check(all(_root(x) for x in (self.bootstrap, self.network, self.activation)), "invalid trust pins")
        uint(self.genesis_ms)
        check(uint(self.slots_per_epoch) and uint(self.slot_ms)
              and type(self.eras) is tuple and self.eras and self.eras[0].first_slot == 0
              and uint(self.end_slot), "invalid bounds")
        for era in self.eras:
            check(uint(era.rule, 32) and _root(era.root) and uint(era.first_slot) < self.end_slot
                  and era.first_slot % self.slots_per_epoch == 0, "unsupported activation")
            check(uint(era.inclusion_epochs, 16), "unsupported inclusion policy")
        check(len({e.root for e in self.eras}) == len(self.eras)
              and all(a.rule <= b.rule and a.first_slot < b.first_slot
                      for a, b in zip(self.eras, self.eras[1:])), "invalid schedule")
        if self.binding is None:
            check(self.config_pin is None, "missing pinned configuration")
            return
        b = self.binding
        check(b[:3] == (self.network, self.activation, self.eras[-1].root)
              and _root(self.config_pin) and b.commitment() == self.config_pin, "wrong configuration pin")
        check(b.cutover < self.end_slot and b.cutover % self.slots_per_epoch == 0
              and uint(self.genesis_ms + b.cutover * self.slot_ms) % DAY_MS == 0, "invalid cutover")
        self.day(b.cutover)

    def day(self, slot):
        return uint(uint(self.genesis_ms + uint(slot) * self.slot_ms) // DAY_MS, 32)

    def at(self, slot):
        check(self.eras[0].first_slot <= uint(slot) < self.end_slot, "outside schedule")
        return next(e for e in reversed(self.eras) if e.first_slot <= slot)

    def select(self, block, role, *, vote_slot=None):
        """Select from the pinned native duty time before decoding its signature."""
        now = self.at(block.slot)
        check(block.slot and block.bootstrap == self.bootstrap and block.network == self.network
              and uint(block.rule, 32) == now.rule and block.schedule_root == now.root, "wrong inclusion block")
        check(role in Roles._fields and (role == "vote") == (vote_slot is not None), "wrong role")
        slot = block.slot if vote_slot is None else uint(vote_slot)
        era = self.at(slot)
        epoch = slot // self.slots_per_epoch
        if role == "vote":
            check(0 < slot < block.slot and epoch + now.inclusion_epochs > block.slot // self.slots_per_epoch,
                  "outside vote window")
        roles = SHS if self.binding and slot >= self.binding.cutover else RELEASED
        return Duty(self.bootstrap, self.network, era.rule, era.root, role, slot, epoch,
                    getattr(roles, role), self.config_pin)

    def match(self, block, role, observed, *, vote_slot=None):
        """Compare the actual native verification context with independent pins."""
        required = self.select(block, role, vote_slot=vote_slot)
        check(observed == required, "wrong signing duty")
        return required


def released(initial):
    """The only built-in release uses BLS for all three duties."""
    schedule, _ = reference(initial)
    eras = tuple(Era(r.number, r.schedule_root, (r.number - 1) * DAY, 2) for r in schedule.rules)
    return Pins(schedule.bootstrap, schedule.network, initial[1], T0_MS, SLOT_MS, EPOCH, eras, len(eras) * DAY)


class Member(NamedTuple):
    index: int
    key_id: bytes
    key_format: str
    active: bool
    first_day: bool
    weight: int


class Point(NamedTuple):
    epoch: int
    root: bytes


class VoteFields(NamedTuple):
    head: bytes
    source: Point
    target: Point
    roster_root: bytes


def native_digest(duty, *, vote=None, block_root=None):
    """The candidate wraps the existing native digest for each duty."""
    role = duty.role
    check(role in ROLE_ID and duty.format in (getattr(RELEASED, role), getattr(SHS, role)), "unknown format")
    check((role == "vote") == (vote is not None) and (role == "proposal") == (block_root is not None),
          "wrong duty fields")
    types = ["bytes32", "bytes32", "uint64"]
    values = [keccak(duty.format.domain), duty.network, duty.signing_time]
    if role == "proposal":
        check(_root(block_root), "missing block root")
        types += ["bytes32"]
        values += [block_root]
    if role == "vote":
        check(uint(vote.target.epoch) == duty.epoch and uint(vote.source.epoch) < max(duty.epoch, 1),
              "wrong checkpoints")
        check(_root(vote.roster_root), "missing roster")
        types += ["bytes32", "uint64", "bytes32", "uint64", "bytes32", "bytes32"]
        values += [vote.head, *vote.source, *vote.target, vote.roster_root]
    check(all(type(x) is bytes and len(x) == 32 for t, x in zip(types, values, strict=True) if t == "bytes32"),
          "invalid digest field")
    return keccak(encode(types, values))


def verify_bls(pins, block, role, signers, signature, *, vote_slot=None, vote=None, block_root=None):
    """Check the native BLS digest with counted, possession-checked roster keys."""
    duty = pins.select(block, role, vote_slot=vote_slot)
    check(duty.format == getattr(RELEASED, role), "SHS duty")
    digest = native_digest(duty, vote=vote, block_root=block_root)
    check(type(signature) is bytes and len(signature) == 96 and 0 < len(signers) <= 4096
          and len({x[0] for x in signers}) == len(signers), "wrong BLS input")
    key = P1()
    for key_id, public, count in signers:
        check(type(public) is bytes and len(public) == 48
              and _hash(b"6529.KeyId.v1", ["uint8", "bytes32"], [4, keccak(public)]) == key_id,
              "wrong BLS key")
        check(uint(count, 16) and (role == "vote" or len(signers) == count == 1), "wrong multiplicity")
        key = key + decode_key(public).scalar_mul(count)
    sig = P2.uncompress(signature)
    check(key != P1() and sig != P2() and sig.compress() == signature
          and final_verify(miller_loop(key, P2.hash_to_group(digest, DST)), miller_loop(G1, sig)),
          "BLS signature rejected")
    return digest


class Grant(NamedTuple):
    """Native roster key ID, immutable absolute range and keys in role-ID order."""
    key_id: bytes
    first_slot: int
    slot_count: int
    keys: tuple[bytes, bytes, bytes]

    def commitment(self):
        check(_root(self.key_id) and 0 < uint(self.slot_count) <= 1 << 32
              and uint(self.first_slot) + self.slot_count <= 1 << 64, "invalid key range")
        check(type(self.keys) is tuple and len(self.keys) == 3
              and all(type(key) is bytes and len(key) == 40 and any(key) for key in self.keys),
              "invalid role keys")
        return _hash(b"6529.NativeShsGrant.v1", ["bytes32", "uint64", "uint64"] + ["bytes32"] * 3,
                     [self.key_id, self.first_slot, self.slot_count, *map(keccak, self.keys)])


def grant_commitment(config_pin, day, roster_root, grants):
    check(_root(config_pin) and _root(roster_root), "invalid day input")
    return _hash(b"6529.NativeShsDay.v1", ["bytes32", "uint32", "bytes32", "bytes32[]"],
                 [config_pin, uint(day, 32), roster_root, [g.commitment() for g in grants]])


def shs_message(config_pin, grant_pin, role, duty_slot, key_id, leaf, digest):
    check(all(_root(x) for x in (config_pin, grant_pin, key_id)) and role in ROLE_ID
          and type(digest) is bytes and len(digest) == 32 and uint(duty_slot), "invalid duty")
    return b"6529SHS1" + _hash(
        b"6529.NativeDuty.v1", ["bytes32", "bytes32", "uint8", "uint64", "bytes32", "uint32", "bytes32"],
        [config_pin, grant_pin, ROLE_ID[role], duty_slot, key_id, uint(leaf, 32), digest])


class Day(NamedTuple):
    """Roster root and ordered key IDs from native verification, independently pinned grants."""
    number: int
    roster_root: bytes
    key_ids: tuple[bytes, ...]
    grants: tuple[Grant, ...]
    grant_pin: bytes


class Request(NamedTuple):
    key: bytes
    message: bytes
    leaf: int


@dataclass(frozen=True)
class Enrollment:
    pins: Pins
    days: tuple[Day, ...]

    def __post_init__(self):
        check(self.pins.binding is not None and type(self.days) is tuple and self.days,
              "missing test configuration")
        first_day = self.pins.day(self.pins.binding.cutover)
        used, seen = {}, set()
        for day in self.days:
            check(day.number not in seen and self.pins.day(0) <= day.number <= self.pins.day(self.pins.end_slot - 1),
                  "repeated or unknown day")
            seen.add(day.number)
            ids = day.key_ids
            check(ids and all(_root(x) for x in ids) and tuple(sorted(set(ids))) == ids, "invalid native order")
            expected = ids if day.number >= first_day else ()
            check(type(day.grants) is tuple and tuple(g.key_id for g in day.grants) == expected, "wrong grant rows")
            check(day.grant_pin == grant_commitment(self.pins.config_pin, day.number, day.roster_root, day.grants),
                  "wrong grant pin")
            for g in day.grants:
                for role, key in enumerate(g.keys, 1):
                    assignment = (role, g.key_id, g.first_slot, g.slot_count)
                    check(used.setdefault(key, assignment) == assignment, "role key reassigned")

    def prepare(self, block, role, index, key_id, *, vote_slot=None, vote=None, block_root=None):
        """Use an index and key ID from the native draw, never from a relayer."""
        duty = self.pins.select(block, role, vote_slot=vote_slot)
        digest = native_digest(duty, vote=vote, block_root=block_root)
        root = vote.roster_root if vote else None
        return self.for_digest(block, role, index, key_id, digest, vote_slot=vote_slot, vote_roster=root)

    def for_digest(self, block, role, index, key_id, native, *, vote_slot=None, vote_roster=None):
        """For a digest independently computed by the native verifier, or byte comparisons only."""
        duty = self.pins.select(block, role, vote_slot=vote_slot)
        check(duty.format == getattr(SHS, role), "BLS duty")
        number = self.pins.day(duty.slot)
        day = next((x for x in self.days if x.number == number), None)
        check(day and uint(index, 32) < len(day.grants) and day.key_ids[index] == key_id,
              "unknown day or signer")
        check(vote_roster == (day.roster_root if role == "vote" else None), "wrong voting roster")
        g = day.grants[index]
        leaf = duty.slot - g.first_slot
        check(0 <= leaf < g.slot_count, "outside key range")
        message = shs_message(self.pins.config_pin, day.grant_pin, role, duty.slot, key_id, leaf, native)
        return Request(g.keys[ROLE_ID[role] - 1], message, leaf)


def verify_shs(request, signature, verify):
    """Require a raw signature under a pinned verifier. No aggregate fallback."""
    check(type(request.key) is bytes and len(request.key) == 40 and any(request.key)
          and type(request.message) is bytes and len(request.message) == 40, "wrong verification inputs")
    check(type(signature) is bytes and len(signature) == 2264
          and int.from_bytes(signature[:4], "big") == uint(request.leaf, 32), "wrong physical leaf")
    check(verify(request.key, request.message, signature) is True, "native signature rejected")


class View(NamedTuple):
    """Counted members in committee order and state after slot processing."""
    slot: int
    roster_root: bytes
    members: tuple[Member, ...]
    day_open: bool
    checkpoint: bytes | None
    justified: Point


class CheckedVote(NamedTuple):
    """Already verified by the native implementation for this exact duty."""
    duty: Duty
    digest: bytes
    fields: VoteFields
    signers: tuple[tuple[bytes, int], ...]


class Inclusion(NamedTuple):
    bits: frozenset[tuple[int, int]]
    first: tuple[tuple[int, int], ...]
    previous_weight: int
    current_weight: int


def include(pins, block, bits, items):
    """Project one block, preserving native order and the epoch's participation bits.

    The caller provides (checked vote, corresponding native view) pairs.
    A rejected item leaves the caller's prior bits unchanged.
    """
    pins.select(block, "proposal")
    seen = set(bits)
    first, digests = [], set()
    weights = [0, 0]
    for vote, view in items:
        duty = pins.match(block, "vote", vote.duty, vote_slot=view.slot)
        check(view.day_open is True and _root(view.roster_root) and vote.fields.roster_root == view.roster_root,
              "unavailable voting roster")
        check(vote.digest == native_digest(duty, vote=vote.fields) and vote.digest not in digests,
              "invalid or repeated vote digest")
        digests.add(vote.digest)
        epoch = duty.epoch
        eligible = (view.checkpoint is not None and view.checkpoint == vote.fields.target.root
                    and view.justified == vote.fields.source)
        check(vote.signers and len(vote.signers) == len(view.members)
              and len({m.index for m in view.members}) == len(view.members)
              and len({m.key_id for m in view.members}) == len(view.members), "different counted members")
        for (key_id, count), member in zip(vote.signers, view.members, strict=True):
            check(_root(member.key_id) and key_id == member.key_id and member.key_format == duty.format.public_key
                  and uint(count, 16) > 0, "wrong signing key or count")
            check(type(member.active) is bool and type(member.first_day) is bool
                  and not (member.active and member.first_day), "invalid activity")
            weight = uint(member.weight)
            bit = (epoch, uint(member.index, 32))
            if bit in seen:
                continue
            seen.add(bit)
            first.append(bit)
            lag = block.slot // pins.slots_per_epoch - epoch
            if lag <= 1 and eligible and member.active:
                weights[lag] += weight
    return Inclusion(frozenset(seen), tuple(first), uint(weights[1]), uint(weights[0]))
