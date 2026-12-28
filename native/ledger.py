"""Deterministic, copy-on-write model. Native operations run AFTER chain authorization.

Only relay() accepts external Ethereum evidence. This offline profile pins synthetic
finality fixtures and cannot operate against either live network.
"""
from dataclasses import dataclass, replace

from eth_abi import encode
from eth_hash.auto import keccak

from .commitment import GENESIS, local

ZERO = bytes(32)
KINDS = ("ETH", "ERC20", "ERC721", "ERC1155")
LOCKED = keccak(b"Locked(bytes32,uint64,bytes32,uint256,uint256)")
ACCEPTED = keccak(b"CheckpointAccepted(bytes32,uint64,bytes32,bytes32,bytes32)")
EXPIRED = keccak(b"Expired(bytes32,uint64,bytes32,address,uint64)")
MESSAGE = keccak(b"6529.bridge.message.v1")
STATE = keccak(b"6529.bridge.reference-state.v1")
LINK = keccak(b"6529.local.link.v1")
LAST = 6
CAPACITY = 64
# Execution hash at block 100 inside the authenticated synthetic bootstrap.
BOOTSTRAP_HASH = bytes.fromhex("bc5c5c62311b75060f4364c6c2adbf8ed1d62ad27fdf71663c5c87676ee3a02a")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def uint(n, bits=256, minimum=0):
    require(type(n) is int and minimum <= n < 1 << bits, "integer out of range")


def identifier(x, size=32):
    require(type(x) is bytes and len(x) == size and any(x), "invalid identifier")


def _set(items, key, value):
    table = dict(items)
    if value:
        table[key] = value
    else:
        table.pop(key, None)
    return tuple(sorted(table.items()))


def _change(items, key, delta):
    amount = dict(items).get(key, 0) + delta
    uint(amount)
    return _set(items, key, amount)


@dataclass(frozen=True, slots=True)
class Asset:
    vault: bytes
    kind: str
    native: bool = False  # True for a 6529 original, wrapped on Ethereum.
    token: bytes = bytes(20)

    def __post_init__(self):
        identifier(self.vault, 20)
        require(self.kind in KINDS and type(self.native) is bool, "asset kind")
        if self.kind == "ETH":
            require(type(self.token) is bytes and self.token == bytes(20) and not self.native,
                    "ETH is canonical on Ethereum")
        else:
            identifier(self.token, 20)

    def units(self, token_id, amount):
        uint(token_id)
        uint(amount, minimum=1)
        require(self.kind not in ("ETH", "ERC20") or token_id == 0, "fungible id")
        require(self.kind != "ERC721" or amount == 1, "NFT amount")


@dataclass(frozen=True, slots=True)
class Message:
    domain: bytes
    adapter: bytes
    nonce: int
    deadline: int
    payload: bytes

    @property
    def payload_hash(self):
        return keccak(self.payload)

    @property
    def leaf(self):
        return keccak(encode(["bytes32", "bytes32", "address", "uint64", "uint64", "bytes32"],
                             [MESSAGE, self.domain, self.adapter, self.nonce,
                              self.deadline, self.payload_hash]))


def _tree(messages, index=None):
    return list_root([m.leaf for m in messages], index)


def list_root(leaves, index=None):
    """F10 OutboxRoot.v2, including its empty-root exception."""
    if index is not None:
        uint(index, 32)
        require(index < len(leaves), "index outside checkpoint")
    if not leaves:
        return ZERO, ()
    node = keccak(b"6529.MerkleNode.v1")
    level = leaves
    siblings = []
    while len(level) > 1:
        if index is not None:
            if (index ^ 1) < len(level):
                siblings.append(level[index ^ 1])
            index >>= 1
        level = [keccak(node + a + b) for a, b in zip(level[::2], level[1::2])] + (
            [level[-1]] if len(level) % 2 else [])
    return keccak(keccak(b"6529.OutboxRoot.v2") + len(leaves).to_bytes(32) + level[0]), tuple(siblings)


@dataclass(frozen=True, slots=True)
class Seal:
    height: int
    state_root: bytes
    outbox_root: bytes
    count: int
    eth_block: int
    checkpoint: bytes
    app_root: bytes


@dataclass(frozen=True, slots=True)
class Ledger:
    domain: bytes
    bridge: bytes
    call_adapter: bytes
    assets: tuple[Asset, ...]
    balances: tuple = ()       # ((vault, id, account), amount)
    supply: tuple = ()         # ((vault, id), original issuance or net imports)
    escrow: tuple = ()         # ((vault, id), outstanding original units)
    pending: tuple = ()        # ((first seal, vault, id, account), amount)
    nonces: tuple = ()         # (account, last included native transaction nonce)
    deposits: tuple = ()       # (vault, nonce), independent of relayer or witness
    refund_owners: tuple = ()  # leaf -> original debited account, deleted on refund
    decisions: tuple = ()      # (authorizing native decision id, exact message leaf)
    blocks: tuple = ()         # (block number, execution hash, event slot)
    accepted: int = 0
    accepted_id: bytes = ZERO
    outbox: tuple[Message, ...] = ()
    seals: tuple[Seal, ...] = ()

    @classmethod
    def genesis(cls, domain, bridge, call_adapter, assets, initial=()):
        identifier(domain)
        identifier(bridge, 20)
        identifier(call_adapter, 20)
        routes = tuple(sorted(assets, key=lambda a: a.vault))
        addresses = [bridge, call_adapter, *(a.vault for a in routes), *(a.token for a in routes)]
        require(len(set(addresses)) == len(addresses), "duplicate contract or origin")
        state = cls(domain, bridge, call_adapter, routes)
        for vault, token_id, owner, amount in initial:
            asset = state._asset(vault)
            require(asset.native, "no initial wrapped balances")
            asset.units(token_id, amount)
            identifier(owner)
            key = (vault, token_id)
            state = replace(state, balances=_change(state.balances, (*key, owner), amount),
                            supply=_change(state.supply, key, amount))
        return state.check()

    def _asset(self, vault):
        identifier(vault, 20)
        for asset in self.assets:
            if asset.vault == vault:
                return asset
        raise ValueError("unknown vault")

    def check(self):
        """Recompute conservation independently of the update counters."""
        totals = dict(self.escrow)
        for key in totals:
            require(self._asset(key[0]).native, "wrapped asset in local escrow")
        for (_, vault, token_id, _), amount in self.pending:
            key = (vault, token_id)
            totals[key] = totals.get(key, 0) + amount
        for (vault, token_id, _), amount in self.balances:
            key = (vault, token_id)
            totals[key] = totals.get(key, 0) + amount
        require(totals == dict(self.supply), "conservation")
        for (vault, token_id), amount in totals.items():
            self._asset(vault).units(token_id, amount)
        return self

    def balance(self, account, vault, token_id=0):
        return dict(self.balances).get((vault, token_id, account), 0)

    def pending_balance(self, account, vault, token_id=0):
        return sum(n for (_, v, i, a), n in self.pending
                   if (v, i, a) == (vault, token_id, account))

    @property
    def eth_block(self):
        return self.blocks[-1][0] if self.blocks else 0

    def relay(self, proof):
        """Verify a finalized event before dispatch. The submitter supplies no root."""
        from ethproof import TEST_ANCHOR, TEST_SLOT, verify
        return self._apply_verified(verify(proof, TEST_ANCHOR, TEST_SLOT))

    def _apply_verified(self, event):
        # Fixture profile. Require a contiguous prefix and keep historical hashes
        # so a late log from an already authenticated block remains deliverable.
        number = event.block_number
        uint(number, 64, 101)
        identifier(event.block_hash)
        uint(event.slot, 64, 1)
        header = (number, event.block_hash, event.slot)
        blocks = self.blocks
        if number <= self.eth_block:
            require(blocks[number - 101] == header, "conflicting event block")
        else:
            if blocks:
                require(number == self.eth_block + 1 and event.parent_hash == blocks[-1][1]
                        and event.slot > blocks[-1][2], "non-contiguous Ethereum history")
            else:
                require(number == 101 and event.parent_hash == BOOTSTRAP_HASH,
                        "fixture starts at the child of the bootstrap")
            blocks += (header,)
        require(len(event.topics) == 4 and len(event.data) == 64, "event encoding")
        for topic in event.topics:
            identifier(topic)
        sig, domain, word, subject = event.topics
        require(domain == self.domain, "wrong bridge domain")
        n = int.from_bytes(word)
        uint(n, 64, 1)
        state = replace(self, blocks=blocks)
        if sig == EXPIRED:
            require(event.emitter == self.bridge and self.accepted > 0, "wrong expiry source")
            require(len(self.seals) < LAST - 1, "no future settlement checkpoint")
            owner = dict(self.refund_owners).get(subject)
            require(owner, "no refundable withdrawal")
            withdrawal = next((m for m in self.messages(self.accepted) if m.leaf == subject), None)
            require(withdrawal is not None and withdrawal.nonce == n, "unsettled withdrawal")
            require(event.data == encode(["address", "uint64"], [withdrawal.adapter, withdrawal.deadline])
                    and number > withdrawal.deadline, "expiry binding")
            vault = withdrawal.adapter
            asset = self._asset(vault)
            # Payload came from our own withdrawal. No amount, ID or recipient from the relayer.
            token_id = int.from_bytes(withdrawal.payload[32:64])
            amount = int.from_bytes(withdrawal.payload[64:])
            asset.units(token_id, amount)
            pos = (vault, token_id)
            state = replace(state, refund_owners=_set(self.refund_owners, subject, None),
                            pending=_change(self.pending, (len(self.seals) + 1, *pos, owner), amount))
            if asset.native:
                return replace(state, escrow=_change(self.escrow, pos, -amount)).check()
            return replace(state, supply=_change(self.supply, pos, amount)).check()
        if sig == LOCKED:
            require(len(self.seals) < LAST - 1, "no future settlement checkpoint")
            asset = self._asset(event.emitter)
            key = (asset.vault, n)
            require(key not in self.deposits, "duplicate deposit")
            token_id, amount = int.from_bytes(event.data[:32]), int.from_bytes(event.data[32:])
            asset.units(token_id, amount)
            pos = (asset.vault, token_id)
            pending = _change(self.pending, (len(self.seals) + 1, *pos, subject), amount)
            state = replace(state, pending=pending, deposits=tuple(sorted((*self.deposits, key))))
            if asset.native:
                return replace(state, escrow=_change(self.escrow, pos, -amount)).check()
            return replace(state, supply=_change(self.supply, pos, amount)).check()

        require(sig == ACCEPTED and event.emitter == self.bridge, "unknown event")
        require(n == self.accepted + 1 and n < len(self.seals), "checkpoint out of order")
        seal = self.seals[n - 1]
        require(number > seal.eth_block, "acknowledgement predates checkpoint")
        require(subject == seal.checkpoint, "checkpoint digest")
        require(event.data == seal.state_root + seal.outbox_root, "checkpoint mismatch")
        balances, waiting = self.balances, []
        for key, amount in self.pending:
            if key[0] <= n:
                balances = _change(balances, key[1:], amount)
            else:
                waiting.append((key, amount))
        return replace(state, balances=balances, pending=tuple(waiting),
                       accepted=n, accepted_id=subject).check()

    def _debit(self, account, tx_nonce, vault, token_id, amount):
        identifier(account)
        uint(tx_nonce, 64, 1)
        require(tx_nonce == dict(self.nonces).get(account, 0) + 1, "account nonce")
        self._asset(vault).units(token_id, amount)
        balances = _change(self.balances, (vault, token_id, account), -amount)
        return replace(self, balances=balances, nonces=_set(self.nonces, account, tx_nonce))

    def transfer(self, account, tx_nonce, vault, recipient, token_id, amount):
        """Native transfer after account authorization. Recipient waits for settlement."""
        require(len(self.seals) < LAST - 1, "no future settlement checkpoint")
        identifier(recipient)
        require(account != recipient, "self transfer")
        state = self._debit(account, tx_nonce, vault, token_id, amount)
        key = (len(self.seals) + 1, vault, token_id, recipient)
        return replace(state, pending=_change(self.pending, key, amount)).check()

    def _append(self, adapter, deadline, payload):
        require(len(self.seals) < LAST - 1, "no future settlement checkpoint")
        require(len(self.outbox) < CAPACITY, "outbox full")
        uint(deadline, 64, self.eth_block + 1)
        nonce = 1 + sum(m.adapter == adapter for m in self.outbox)
        uint(nonce, 64)
        uint(len(self.outbox) + 1, 32)
        msg = Message(self.domain, adapter, nonce, deadline, payload)
        return replace(self, outbox=(*self.outbox, msg)).check()

    def withdraw(self, account, tx_nonce, vault, recipient, token_id, amount, deadline):
        """After authorization, lock an original or burn a wrapped balance atomically."""
        identifier(recipient, 20)
        asset = self._asset(vault)
        require(recipient not in (asset.vault, asset.token), "invalid recipient")
        state = self._debit(account, tx_nonce, vault, token_id, amount)
        key = (vault, token_id)
        if asset.native:
            state = replace(state, escrow=_change(self.escrow, key, amount))
        else:
            state = replace(state, supply=_change(self.supply, key, -amount))
        payload = encode(["address", "uint256", "uint256"], [recipient, token_id, amount])
        state = state._append(vault, deadline, payload)
        return replace(state, refund_owners=_set(self.refund_owners, state.outbox[-1].leaf, account))

    def decide(self, decision_id, target, code_hash, value, gas_limit, data, return_hash, deadline):
        """Called only by the native decision reducer with its exact approved action."""
        identifier(decision_id)
        require(decision_id not in dict(self.decisions), "duplicate decision")
        identifier(target, 20)
        require(target not in (self.call_adapter, self.bridge)
                and all(target != a.vault for a in self.assets), "reserved target")
        identifier(code_hash)
        identifier(return_hash)
        uint(value)
        uint(gas_limit, 64, 5_000)
        require(gas_limit <= 5_000_000, "gas cap")
        require(type(data) is bytes and 4 <= len(data) <= 8192 and any(data[:4]), "calldata")
        payload = encode(["address", "bytes32", "uint256", "uint64", "bytes", "bytes32"],
                         [target, code_hash, value, gas_limit, data, return_hash])
        state = self._append(self.call_adapter, deadline, payload)
        return replace(state, decisions=_set(self.decisions, decision_id, state.outbox[-1].leaf))

    @property
    def outbox_root(self):
        return _tree(self.outbox)[0]

    @property
    def state_root(self):
        """Last sealed state, excluding any subsequent transitions."""
        require(self.seals, "unsealed genesis")
        return self.seals[-1].state_root

    def seal(self, height):
        uint(height, 64, 1)
        require(height == len(self.seals) + 1 and height <= LAST, "invalid checkpoint height")
        outbox = self.outbox_root
        # A domain-specific commitment for this model, separate from P61's state tree.
        flat = lambda table: [(*key, n) for key, n in table]
        app = keccak(encode([
            "bytes32", "bytes32", "address", "address", "(address,uint8,bool,address)[]",
            "uint64", "bytes32", "bytes32", "uint32", "uint64", "bytes32",
            "(address,uint256,bytes32,uint256)[]", "(address,uint256,uint256)[]",
            "(address,uint256,uint256)[]", "(uint64,address,uint256,bytes32,uint256)[]",
            "(bytes32,uint64)[]", "(address,uint64)[]", "(bytes32,bytes32)[]",
            "(uint64,bytes32,uint64)[]", "(bytes32,bytes32)[]"
        ], [
            STATE, self.domain, self.bridge, self.call_adapter,
            [(a.vault, KINDS.index(a.kind), a.native, a.token) for a in self.assets],
            height, self.state_root if self.seals else ZERO, outbox, len(self.outbox),
            self.accepted, self.accepted_id, flat(self.balances), flat(self.supply),
            flat(self.escrow), flat(self.pending), self.nonces, self.deposits,
            self.decisions, self.blocks, self.refund_owners
        ]))
        state = local(height, app, outbox)
        parent = self.seals[-1].checkpoint if self.seals else GENESIS
        checkpoint = keccak(encode(["bytes32", "bytes32", "(uint64,bytes32,bytes32,bytes32,uint32)"],
                                   [LINK, self.domain, (height, parent, state, outbox, len(self.outbox))]))
        record = Seal(height, state, outbox, len(self.outbox), self.eth_block, checkpoint, app)
        return replace(self, seals=(*self.seals, record))

    def messages(self, height):
        uint(height, 64, 1)
        require(height <= len(self.seals), "unsealed height")
        return self.outbox[:self.seals[height - 1].count]

    def path(self, height, index):
        return _tree(self.messages(height), index)[1]
