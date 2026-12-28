"""Bounded recovery drills in the existing synthetic Ethereum receipt model."""

import json
from time import perf_counter_ns

from eth_hash.auto import keccak

from ethproof import Log, TEST_ANCHOR, TEST_SLOT, verify
from ethproof.beacon import Anchor, MAX_AGE_EPOCHS, finalize, header, require
from ethproof.fixtures import START, _block, _bootstrap, _update, make_chain
from native.ledger import ACCEPTED, LOCKED, Asset, Ledger


def word(n):
    return n.to_bytes(32, "big")


DOMAIN = keccak(b"reproduction.only")
VAULT, BRIDGE, ACCOUNT = (bytes([i]) * 20 for i in (1, 2, 3))
ALICE = word(4)


def deposit(n, amount):
    # Independent encoding of the event expected from the old synthetic vault.
    return Log(VAULT, (keccak(b"Locked(bytes32,uint64,bytes32,uint256,uint256)"),
                       DOMAIN, word(n), ALICE), word(0) + word(amount))


def rejected(fn, reason):
    try:
        fn()
    except ValueError as exc:
        if reason in str(exc):
            return
        raise
    raise RuntimeError(f"unexpected acceptance ({reason})")


def rotate():
    # Same-period rotation of a *local* test pin. Authenticate the intermediate
    # bootstrap from the original pin before expiry. Its committee stays fixed.
    bootstrap = _bootstrap()
    old = header(bootstrap["header"])
    middle = _block(START + 32, 101, old, state=old.state)
    transition = _update(middle, 342)
    pin = finalize(bootstrap, [transition], TEST_ANCHOR, TEST_SLOT)
    rotated = Anchor(pin.root, TEST_ANCHOR.genesis_validators_root)
    new_bootstrap = dict(bootstrap, header=middle)
    end = _block(START + 128, 102, header(middle))
    next_update = _update(end, 342)
    boundary = START + 32 * (MAX_AGE_EPOCHS + 1)
    rejected(lambda: finalize(bootstrap, [transition], TEST_ANCHOR, boundary), "stale")
    rejected(lambda: finalize(new_bootstrap, [next_update], TEST_ANCHOR, boundary), "untrusted")
    fresh = finalize(new_bootstrap, [next_update], rotated, boundary)
    require(fresh == finalize(bootstrap, [transition, next_update], TEST_ANCHOR, TEST_SLOT),
            "divergent rotated history")
    return {"rotated_slot": pin.slot, "reached_slot": fresh.slot, "stale_rejected_at": boundary}


def wire(proof):
    return json.dumps(proof, separators=(",", ":")).encode()


def recover():
    # 31 deposits leave one block for the ack within make_chain's 32-block limit.
    start = Ledger.genesis(DOMAIN, BRIDGE, ACCOUNT, [Asset(VAULT, "ETH")])
    blocks = [[deposit(i, i)] for i in range(1, 32)]
    # A stops before submission. Its tentative view says 999, with no finality.
    tentative = make_chain([[deposit(1, 999)]])[0][0]
    rejected(lambda: start.relay(dict(tentative, updates=[])), "update count")
    # After inclusion, A loses its witness. B rebuilds from the canonical input.
    started = perf_counter_ns()
    proofs = [wire(batch[0]) for batch in make_chain(blocks)]
    elapsed = perf_counter_ns() - started
    sizes = list(map(len, proofs))
    rejected(lambda: start.relay(dict(json.loads(proofs[0]), nodes=[])), "proof length")
    rejected(lambda: start.relay(proofs[1]), "starts at the child")
    state = start
    began = perf_counter_ns()
    for n, evidence in enumerate(proofs, 1):
        state = state.relay(evidence)
        require(state.eth_block == 100 + n and state.pending_balance(ALICE, VAULT) == n * (n + 1) // 2
                and state.balance(ALICE, VAULT) == 0, "backlog credit")
    duration = perf_counter_ns() - began
    first = verify(proofs[0], TEST_ANCHOR, TEST_SLOT)
    require(first.data == word(0) + word(1), "replacement deposit")
    state = state.seal(1).seal(2)
    seal = state.seals[0]
    expected = Log(BRIDGE, (keccak(b"CheckpointAccepted(bytes32,uint64,bytes32,bytes32,bytes32)"),
                            DOMAIN, word(1), seal.checkpoint), seal.state_root + seal.outbox_root)
    require(first.topics[0] == LOCKED and expected.topics[0] == ACCEPTED, "event signatures")
    # B stops just before acknowledgement. A knows only the event history.
    del proofs
    regenerated = make_chain(blocks + [[expected]])
    rejected(lambda: state.relay(regenerated[0][0]), "duplicate deposit")
    receipt = wire(regenerated[-1][0])
    settled = state.relay(receipt)
    rejected(lambda: settled.relay(receipt), "checkpoint out of order")
    require(settled.accepted == 1 and settled.balance(ALICE, VAULT) == 496
            and settled.pending_balance(ALICE, VAULT) == 0, "settlement")
    # Replay the whole canonical input, without cached local state or progress.
    rebuilt = start
    for batch in regenerated[:-1]:
        rebuilt = rebuilt.relay(batch[0])
    require(rebuilt.seal(1).seal(2).relay(receipt) == settled, "restart divergence")
    return {"deposit_count": 31, "pending_before_ack": 496, "available_after_ack": 496,
            "first_to_finalized_slots": first.finalized_slot - first.slot,
            "deposit_json_bytes": sum(sizes), "largest_json_bytes": max(sizes),
            "ack_json_bytes": len(receipt), "generate_ns": elapsed, "catch_up_ns": duration,
            "rotation": rotate()}
