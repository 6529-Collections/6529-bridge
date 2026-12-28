"""Small state trees for record interoperability. No native vote is simulated here."""

from dataclasses import dataclass

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, u
from tools.r19.shs_cost import NATIVE_STATE, STATE

from .action import Action

DAY_MS = 86_400_000
START = 20746 * DAY_MS
STEP = 300_000
ZERO = bytes(32)
OBS = f"({STATE},uint64,uint64,bytes32)"


def h(label, *words):
    return keccak(keccak(b"6529." + label.encode()) + b"".join(words))


def bit(path, depth):
    return (path >> (255 - depth)) & 1


def path_of(key):
    return int.from_bytes(h("StatePath.v1", key), "big")


def branch(items, wanted, depth=0):
    """Return the root and CE proof suffix. Only materialize the selected branch."""
    if len(items) < 2:
        proof = b"\0" + u(depth, 2)
        if not items:
            return ZERO, proof + b"\x02\0", 0, []
        ((key, value),) = items
        path = u(path_of(key), 32)
        leaf = h("StateLeaf.v1", path, keccak(value))
        if key == wanted:
            return leaf, b"\1" + u(len(value), 4) + value + u(depth, 2) + b"\1\0", 0, []
        return leaf, proof + b"\3\1" + path + keccak(value), 0, []
    check(depth < 256, "nonunique key")
    subsets = [[], []]
    for k, v in items:
        subsets[bit(path_of(k), depth)].append((k, v))
    side = bit(path_of(wanted), depth)
    node, proof, bitmap, siblings = branch(subsets[side], wanted, depth + 1)
    sibling = branch(subsets[1 - side], wanted, depth + 1)[0]
    if sibling != ZERO:
        bitmap |= 1 << (255 - depth)
        siblings.append(sibling)
    children = (sibling, node) if side else (node, sibling)
    return h("StateNode.v1", *children), proof, bitmap, siblings


def opening(data, key):
    registration = key.startswith(b"\x0c")
    items = [(k, v) for k, v in data.items() if k.startswith(b"\x0c") == registration]
    tree, proof, bitmap, siblings = branch(items, key)
    root = h(
        "RegistrationRoot.v1" if registration else "AppStateRoot.v1",
        u(len(items), 32),
        tree,
    )
    payload = (
        u(2 if registration else 1, 1)
        + u(len(items), 8)
        + tree
        + u(len(key), 4)
        + key
        + proof
        + u(bitmap, 32)
        + u(len(siblings), 4)
        + b"".join(siblings)
    )
    return root, payload


def commitment(o):
    return keccak(encode([OBS], [o]))


@dataclass(frozen=True)
class Snapshot:
    observed: tuple
    header: bytes
    data: dict

    def prove(self, key):
        return self.header + opening(self.data, key)[1]

    @property
    def root(self):
        return self.observed[0][1]


def snapshot(
    t,
    slot,
    data,
    *,
    genesis=START,
    through=None,
    voting=None,
    rule=20,
    at=None,
    schedule=None,
):
    day_one = slot < t.activation_slot
    roster = t.previous.root if day_one else t.current.root
    next_root, next_slot = (t.current.root, t.activation_slot) if day_one else (ZERO, 0)
    when = genesis + STEP * slot
    # One skipped source slot keeps heights distinct from slots.
    height = slot - 1
    epoch = slot // 8
    release = t.schedule_root if schedule is None else schedule
    app = opening(data, b"\x16\x08")[0]
    registry = opening(data, b"\x0c\x17")[0]
    fields = (
        t.network,
        rule,
        height,
        when,
        epoch,
        app,
        registry,
        ZERO,
        ZERO,
        ZERO,
        ZERO,
        roster,
        next_root,
        next_slot,
        ZERO,
        ZERO,
        release,
    )
    encoded = (
        t.network
        + u(rule, 4)
        + u(height, 8)
        + u(when, 8)
        + u(epoch, 8)
        + b"".join(fields[5:13])
        + u(next_slot, 8)
        + b"".join(fields[14:])
    )
    check(len(encoded) == 420, "CE")
    state = keccak(
        encode(["bytes32", NATIVE_STATE], [keccak(b"6529.State.v2"), fields])
    )
    fields_hash = keccak(b"illustrative header" + u(slot, 8))
    root = h("BlockRoot.v1", u(1, 32), state, fields_hash)
    selected = (
        t.network,
        root,
        state,
        epoch,
        slot,
        height,
        when,
        rule,
        release,
        roster,
        ZERO,
        20,
    )
    observation = (
        selected,
        slot + 16 if at is None else at,
        slot + 24 if through is None else through,
        roster if voting is None else voting,
    )
    return Snapshot(
        observation, bytes.fromhex("411400010001") + fields_hash + encoded, data
    )


def action(t, number, offset_ms=0):
    when = START + 302 * STEP
    return Action(
        t.network,
        keccak(b"proposal" + u(number, 4)),
        keccak(b"record" + u(number, 4)),
        START + 291 * STEP,
        when + 5 * STEP + offset_ms,
        when + 20 * STEP + offset_ms,
    )
