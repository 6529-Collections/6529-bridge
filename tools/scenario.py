"""Rebuild receipt witnesses and replay the native state for the EVM tests."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import subprocess

import rlp
from eth_abi import decode, encode
from eth_hash.auto import keccak

from ethproof import Log
from ethproof.fixtures import make_chain
from native.commitment import GENESIS, ROSTER, RULE
from native.ledger import ACCEPTED, EXPIRED, LOCKED, Asset, Ledger
from . import dummy

CERT = ["(uint64,bytes32,bytes32,bytes32,uint32)", "bytes32[]", "(uint8,bytes)[]"]
CLAIM = ["(address,uint64,uint64,bytes32)", "(uint64,uint32,bytes32[])", "bytes"]
VOTERS = [0, 1, 2, 3, 6]  # 13 of 18. The first four alone reach exactly two thirds.
ROOT, FIX = dummy.ROOT, dummy.FIX
ACCOUNT = keccak(b"native fixture user")
HOLDER = bytes.fromhex("55" * 20)


def created(nonce, creator=bytes.fromhex("99" * 20)):
    return keccak(rlp.encode([creator, nonce]))[-20:]


BRIDGE, TARGET, EXECUTOR = created(1), created(2), created(3)
DOMAIN = keccak(encode(["bytes32"] * 4 + ["uint256", "address"] + ["uint64"] * 4,
                       [keccak(b"6529.bridge.domain.v1"), GENESIS, RULE, ROSTER,
                        31337, BRIDGE, 1, 1_800_000_000, 240, 6]))
ROUTES = [Asset(created(7), "ETH")]
for i, kind in enumerate(("ERC20", "ERC721", "ERC1155") * 2):
    v = created(i + 8)
    ROUTES.append(Asset(v, kind, i >= 3, created(1, v) if i >= 3 else created(4 + i)))
AMOUNTS = [(0, 1000), (0, 555), (101, 1), (102, 9), (0, 321), (201, 1), (202, 17)]


def locked(i):
    return Log(ROUTES[i].vault, (LOCKED, DOMAIN, (1).to_bytes(32), ACCOUNT),
               encode(["uint256", "uint256"], (102, 18) if i == 3 else AMOUNTS[i]))


def expired(m):
    return Log(BRIDGE, (EXPIRED, DOMAIN, m.nonce.to_bytes(32), m.leaf),
               encode(["address", "uint64"], [m.adapter, m.deadline]))


def acknowledged(state, h):
    seal = state.seals[h-1]
    return Log(BRIDGE, (ACCEPTED, DOMAIN, h.to_bytes(32), seal.checkpoint),
               seal.state_root + seal.outbox_root)


def log_hash(event):
    return keccak(encode(["address", "bytes32[]", "bytes"], [event.emitter, event.topics, event.data]))


def execute(target_hash):
    blocks = []
    initial = [(route.vault, tid, ACCOUNT, qty * (2 if route.kind == "ERC1155" else 1))
               for route, (tid, qty) in zip(ROUTES, AMOUNTS) if route.native]
    state = Ledger.genesis(DOMAIN, BRIDGE, EXECUTOR, ROUTES, initial)

    def relay(logs):
        nonlocal state
        blocks.append(logs)
        # Use only the prefix known at this step. A later acknowledgement
        # cannot supply finality for its own prerequisite.
        for proof in make_chain(blocks)[-1]:
            state = state.relay(proof)

    def check_range(indices, available):
        for i in indices:
            vault, (tid, qty) = ROUTES[i].vault, AMOUNTS[i]
            if i in (3, 6):
                qty *= 2
            assert state.balance(ACCOUNT, vault, tid) == (qty if available else 0)
            assert state.pending_balance(ACCOUNT, vault, tid) == (0 if available else qty)

    relay([locked(i) for i in range(4)])
    check_range(range(4), False)
    state = state.seal(1).seal(2)
    relay([acknowledged(state, 1)])
    check_range(range(7), True)
    for i, (route, (tid, qty)) in enumerate(zip(ROUTES, AMOUNTS)):
        state = state.withdraw(ACCOUNT, i+1, route.vault, HOLDER, tid, qty, 150)
    calldata = keccak(b"configure(uint256)")[:4] + (6529).to_bytes(32)
    state = state.decide(keccak(b"dummy decision"), TARGET, target_hash, 17, 125000, calldata,
                         keccak((6529).to_bytes(32)), 150)
    # Two additional withdrawals have deliberately short deadlines.
    for tx, i in enumerate((3, 6), 8):
        state = state.withdraw(ACCOUNT, tx, ROUTES[i].vault, HOLDER, *AMOUNTS[i], 103)
    state = state.seal(3)
    relay([acknowledged(state, 2)])
    state = state.seal(4)
    # EVM delivers the eight leaves after the fourth certified link.
    # Three Locked events come from burning native representations.
    relay([acknowledged(state, 3)] + [locked(i) for i in range(4, 7)]
          + [expired(m) for m in state.outbox[8:]])
    assert state.pending_balance(ACCOUNT, ROUTES[3].vault, 102) == 9
    check_range(range(4, 7), False)
    state = state.seal(5)
    relay([acknowledged(state, 4)])
    check_range(range(4, 7), False)
    state = state.seal(6)
    relay([acknowledged(state, 5)])
    check_range(range(4, 7), True)
    assert not state.escrow and not state.pending
    assert state.balance(ACCOUNT, ROUTES[3].vault, 102) == 9
    assert len(state.check().supply) == 4 and len(state.deposits) == 7 and state.accepted == 5
    return state, blocks


def run(write=False):
    if not __debug__:
        raise ValueError("Run the checks without Python optimization")
    code = subprocess.check_output(["forge", "inspect", "--offline", "Setting", "deployedBytecode"],
                                   cwd=ROOT, text=True).strip()
    target_hash = keccak(bytes.fromhex(code.removeprefix("0x")))
    state, blocks = execute(target_hash)
    manifest = {"domain": DOMAIN.hex(), "targetCodeHash": target_hash.hex(),
                "bridge": BRIDGE.hex(), "checkpoints": [], "files": {}}

    def check(path, data):
        if write:
            (FIX / path).write_bytes(data)
        assert (FIX / path).read_bytes() == data, path
        manifest["files"][path] = sha256(data).hexdigest()

    if write:
        with ThreadPoolExecutor(7) as pool:
            keys = list(pool.map(dummy.key, range(7)))
            assert dummy.roster(keys) == ROSTER
            dummy.vectors(keys)
            jobs = {(s.height, i): pool.submit(dummy.sign, keys[i][1], s.checkpoint)
                    for s in state.seals for i in VOTERS}
    for seal in state.seals:
        h = seal.height
        path = f"cert{h}.abi"
        prior = state.seals[h-2] if h > 1 else None
        fields = (h, prior.checkpoint if prior else GENESIS, seal.app_root, seal.outbox_root, seal.count)
        leaves = [m.leaf for m in state.messages(h)[prior.count if prior else 0:]]
        if write:
            votes = [(i, jobs[h, i].result()) for i in VOTERS]
        else:
            votes = decode(CERT, (FIX / path).read_bytes())[2]
            assert [v[0] for v in votes] == VOTERS
        check(path, encode(CERT, [fields, leaves, votes]))
        manifest["checkpoints"].append({"height": h, "checkpoint": seal.checkpoint.hex(),
                                       "app": seal.app_root.hex(), "state": seal.state_root.hex(), "count": seal.count,
                                       "outbox": seal.outbox_root.hex()})
    for j, msg in enumerate(state.messages(3)):
        check(f"claim{j}.abi", encode(CLAIM, [
            (msg.adapter, msg.nonce, msg.deadline, msg.payload_hash), (3, j, state.path(3, j)), msg.payload]))
    check("events.abi", encode(["bytes32", "bytes32[]"], [DOMAIN, [log_hash(log)
                                      for block in blocks for log in block]]))
    manifest["files"]["sig.bin"] = sha256((FIX / "sig.bin").read_bytes()).hexdigest()
    encoded = (json.dumps(manifest, indent=2) + "\n").encode()
    if write:
        (FIX / "manifest.json").write_bytes(encoded)
    assert (FIX / "manifest.json").read_bytes() == encoded
    print("OK: 14 authenticated fixture logs, 6 headers, 5 acknowledgements, 8 deliveries, 2 refunds")
    print("OK: custody and supply conserved across 7 routes, all three native originals returned")
    print("Run forge test --offline to verify the certificates and actual EVM effects.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    run(parser.parse_args().write)
