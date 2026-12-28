"""Bounded Fulu light client for offline verification. No force update or optimistic path."""

from dataclasses import dataclass
from hashlib import sha256
from functools import lru_cache

from pyblst import BlstP1Element as P1, BlstP2Element as P2, final_verify, miller_loop

# Same BLS suite as Ethereum's FastAggregateVerify. Keys are authenticated via
# the bootstrap and sync committee branches. Registration PoP belongs to Ethereum.
G1 = P1.uncompress(bytes.fromhex(
    '97f1d3a73197d7942695638c4fa9ac0fc3688c4f9774b905a14e3a3f171bac58'
    '6c55e83ff97a1aeffb3af00adb22c6bb'))
DST = b'BLS_SIG_BLS12381G2_XMD:SHA-256_SSWU_RO_POP_'
ZERO = bytes(32)
PERIOD = 32 * 256
# Frozen compatibility window from 6529validator 0.31.11. No scheduled upgrade assumed.
START_EPOCH, END_EPOCH = 411392, 502988
MAX_AGE_EPOCHS = 3532


@dataclass(frozen=True)
class Anchor:
    root: bytes
    genesis_validators_root: bytes


@dataclass(frozen=True)
class Header:
    slot: int
    root: bytes
    parent: bytes
    state: bytes
    block_number: int
    block_hash: bytes
    parent_hash: bytes
    receipts_root: bytes


def require(test, reason):
    if not test:
        raise ValueError(reason)


def schema(data, fields):
    require(type(data) is dict and data.keys() == set(fields.split()), "unexpected fields")


def uint(value, bits=64):
    # Beacon REST encodes integers as strings.
    require(type(value) is str and 0 < len(value) <= 78 and value.isascii() and
            value.isdecimal() and (len(value) == 1 or value[0] != '0'), "bad decimal")
    n = int(value)
    require(n < 1 << bits, "integer overflow")
    return n


def raw(value, size=None, limit=32):
    require(type(value) is str and value.startswith('0x') and len(value) % 2 == 0 and
            len(value) <= 2 + 2 * (size if size is not None else limit), "bad hex")
    result = bytes.fromhex(value[2:])
    require(len(result) * 2 + 2 == len(value) and (size is None or len(result) == size),
            "bad hex length")
    return result


def root(value):
    return raw(value, 32)


def digest(data):
    return sha256(data).digest()


def chunk(number):
    return number.to_bytes(32, 'little')


def tree(nodes):
    """SSZ merkleize for fixed-size containers or vectors with at least one chunk."""
    nodes = nodes + [ZERO] * ((1 << (len(nodes) - 1).bit_length()) - len(nodes))
    while len(nodes) > 1:
        nodes = [digest(nodes[i] + nodes[i + 1]) for i in range(0, len(nodes), 2)]
    return nodes[0]


def branch(leaf, siblings, index):
    require(type(siblings) is list and len(siblings) == index.bit_length() - 1,
            "SSZ branch length")
    for value in siblings:
        sibling = root(value)
        leaf = digest(sibling + leaf if index & 1 else leaf + sibling)
        index >>= 1
    return leaf


def execution_root(e):
    schema(e, "parent_hash fee_recipient state_root receipts_root logs_bloom prev_randao "
           "block_number gas_limit gas_used timestamp extra_data base_fee_per_gas block_hash "
           "transactions_root withdrawals_root blob_gas_used excess_blob_gas")
    bloom = raw(e['logs_bloom'], 256)
    extra = raw(e['extra_data'])
    return tree([
        root(e['parent_hash']), raw(e['fee_recipient'], 20).ljust(32, b'\0'),
        root(e['state_root']), root(e['receipts_root']),
        tree([bloom[i:i + 32] for i in range(0, 256, 32)]), root(e['prev_randao']),
        chunk(uint(e['block_number'])), chunk(uint(e['gas_limit'])),
        chunk(uint(e['gas_used'])), chunk(uint(e['timestamp'])),
        digest(extra.ljust(32, b'\0') + chunk(len(extra))), chunk(uint(e['base_fee_per_gas'], 256)),
        root(e['block_hash']), root(e['transactions_root']), root(e['withdrawals_root']),
        chunk(uint(e['blob_gas_used'])), chunk(uint(e['excess_blob_gas'])),
    ])


def check_slot(slot):
    require(type(slot) is int and START_EPOCH <= slot // 32 < END_EPOCH, "unknown fork")


def header(data):
    schema(data, "beacon execution execution_branch")
    b, e = data['beacon'], data['execution']
    schema(b, "slot proposer_index parent_root state_root body_root")
    slot = uint(b['slot'])
    check_slot(slot)
    body = branch(execution_root(e), data['execution_branch'], 25)
    require(body == root(b['body_root']), "execution payload branch")
    parent, state = root(b['parent_root']), root(b['state_root'])
    block = tree([chunk(slot), chunk(uint(b['proposer_index'])), parent, state, body])
    return Header(slot, block, parent, state, uint(e['block_number']), root(e['block_hash']),
                  root(e['parent_hash']), root(e['receipts_root']))


def committee(data):
    schema(data, "pubkeys aggregate_pubkey")
    values = data['pubkeys']
    require(type(values) is list and len(values) == 512, "committee size")
    keys = tuple(raw(value, 48) for value in values)
    aggregate = raw(data['aggregate_pubkey'], 48)
    leaves = [digest(key + bytes(16)) for key in keys]
    return keys, digest(tree(leaves) + digest(aggregate + bytes(16)))


def signed_message(attested, genesis):
    # All supported signature_slot - 1 values are Fulu.
    domain = b'\x07\0\0\0' + digest(b'\x06' + bytes(31) + genesis)[:28]
    return P2.hash_to_group(digest(attested.root + domain), DST)


@lru_cache(maxsize=1024)
def decode_key(key):
    point = P1.uncompress(key)
    require(point != P1() and point.compress() == key, "invalid BLS key")
    return point


def check_signature(aggregate, attested, keys, genesis):
    schema(aggregate, "sync_committee_bits sync_committee_signature")
    bits = int.from_bytes(raw(aggregate['sync_committee_bits'], 64), 'little')
    require(bits.bit_count() * 3 >= 512 * 2, "insufficient participation")
    key = P1()
    for i, encoded in enumerate(keys):
        if (bits >> i) & 1:
            key = key + decode_key(encoded)
    sig = raw(aggregate['sync_committee_signature'], 96)
    point = P2.uncompress(sig)
    require(key != P1() and point != P2() and point.compress() == sig, "invalid aggregate")
    require(final_verify(miller_loop(key, signed_message(attested, genesis)),
                         miller_loop(G1, point)), "invalid signature")


def finalize(bootstrap, updates, anchor: Anchor, now: int):
    """Start from a local pinned beacon root. Each update must carry finality."""
    check_slot(now)
    require(type(anchor) is Anchor and type(anchor.root) is bytes and
            type(anchor.genesis_validators_root) is bytes and
            len(anchor.root) == len(anchor.genesis_validators_root) == 32, "anchor")
    schema(bootstrap, "header current_sync_committee current_sync_committee_branch")
    current = header(bootstrap['header'])
    require(current.root == anchor.root, "untrusted bootstrap")
    require(current.slot < now and now // 32 - current.slot // 32 <= MAX_AGE_EPOCHS,
            "stale or future bootstrap")
    keys, leaf = committee(bootstrap['current_sync_committee'])
    require(branch(leaf, bootstrap['current_sync_committee_branch'], 86) == current.state,
            "bootstrap committee branch")
    start = current.slot
    next_keys = None
    require(type(updates) is list and 1 <= len(updates) <= 16, "update count")

    for u in updates:
        has_next = type(u) is dict and 'next_sync_committee' in u
        schema(u, "attested_header finalized_header finality_branch sync_aggregate signature_slot"
               + (" next_sync_committee next_sync_committee_branch" if has_next else ""))
        a, f = header(u['attested_header']), header(u['finalized_header'])
        sig = uint(u['signature_slot'])
        require(current.slot <= f.slot <= a.slot < sig <= now and current.slot < a.slot,
                "slot order")
        require(f.slot > current.slot or f.root == current.root, "conflicting finality")
        require(f.slot == current.slot or f.block_number > current.block_number, "block order")
        check_slot(sig - 1)
        period, signing = current.slot // PERIOD, sig // PERIOD
        require(signing == period or (signing == period + 1 and next_keys is not None),
                "missing committee transition")
        require(branch(f.root, u['finality_branch'], 169) == a.state, "finality branch")
        candidate = None
        if has_next:
            # Narrower than the general spec to avoid learning from a boundary-straddling update.
            require(a.slot // PERIOD == f.slot // PERIOD, "ambiguous committee period")
            candidate, leaf = committee(u['next_sync_committee'])
            require(branch(leaf, u['next_sync_committee_branch'], 87) == a.state,
                    "next committee branch")
        check_signature(u['sync_aggregate'], a, keys if signing == period else next_keys,
                        anchor.genesis_validators_root)
        if f.slot // PERIOD == period + 1:
            keys, next_keys = next_keys, candidate
        elif has_next:
            require(next_keys is None or next_keys == candidate, "committee disagreement")
            next_keys = candidate
        current = f

    require(current.slot > start, "no finalized progress")
    return current
