"""Reconstruct the fixed local Rule Set 19 transcript without the validator.

All roots here are test inputs. This reader does not verify source finality,
Ethereum inclusion, votes, transaction authorization or line admission.
"""

import argparse
import json
from pathlib import Path
from struct import pack

from eth_abi import decode
from eth_hash.auto import keccak

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/r19/outbox/vectors.json"
NETWORK = bytes([7]) * 32
DESTINATION = 31337
NOW = 1_800_000_000
POLICY = [2, 3, 1, 2, 1, 2, 604_800_000]
COUNTER_HASH = bytes.fromhex("c56073f1861dd07bc2a7d9ac0f962cfbe7ce62e245c0bab22fa8d0e54c5d27eb")
CALLDATA = keccak(b"increment()")[:4]


def hx(raw):
    return "0x" + raw.hex()


def address(octet):
    return bytes([octet]) * 20


ALICE, BOB, RELAYER = map(address, [0x11, 0x22, 0x33])


def words(*args):
    return b"".join(
        x.to_bytes(32, "big") if isinstance(x, int) else x.rjust(32, b"\0")
        for x in args
    )


def tagged(domain, *args):
    return words(keccak(domain.encode("ascii")), *args)


def commit(domain, *args):
    return keccak(tagged(domain, *args))


def path(leaves, index):
    """Split at the largest power of two strictly below the subtree size."""
    if len(leaves) == 1:
        return leaves[0], []
    split = 1 << ((len(leaves) - 1).bit_length() - 1)
    left, lpath = path(leaves[:split], index)
    right, rpath = path(leaves[split:], index - split)
    siblings = lpath + [hx(right)] if index < split else rpath + [hx(left)]
    return commit("6529.MerkleNode.v1", left, right), siblings


def opening(leaves, index):
    if not 0 <= index < len(leaves):
        raise ValueError("Outbox index outside the committed list")
    top, siblings = path(leaves, index)
    root = commit("6529.OutboxRoot.v2", len(leaves), top)
    return dict(count=len(leaves), siblings=siblings, root=hx(root))


def transcript():
    closed = commit("6529.ProtocolRule.v1", keccak(b"BRIDGE_LINE"), 0)
    network = keccak(b"NETWORK")
    policy = commit("6529.ProtocolRule.v1", network, keccak(pack(">6HQ", *POLICY)))
    system = commit("6529.SystemAccount.v1", network)
    ids, entries = [], []

    def append(kind, issuer, rule, line, register, start, notice, end, source, payload):
        index = len(ids)
        origin = keccak(source)
        digest = keccak(payload)
        reg = address(register)
        leaf = commit(
            "6529.OutboxEntry.v1", NETWORK, DESTINATION, index, 3, issuer, rule,
            line, 0, kind, digest, start, notice, end, origin, reg,
        )
        ids.append(leaf)
        entries.append(dict(
            index=index, issuerKind=3, issuer=hx(issuer), policyHash=hx(rule),
            line=hx(line), seq=0, kind=kind, dataHash=hx(digest), notBefore=start,
            noticeSec=notice, expiresAt=end, origin=hx(origin), register=hx(reg),
            registerLine=register, entryId=hx(leaf), payload=hx(payload), **opening(ids, index),
        ))

    gateway = commit("6529.DerivedId.v1", 0, 1, 0x1601)
    escrow = commit("6529.DerivedId.v1", 0, 2, 0x1601)
    append(3, gateway, closed, address(3), 1, NOW, 0, NOW + 604800, b"test lock",
           tagged("6529.OutboxMint.v1", gateway, 1, ALICE, 100))
    append(4, escrow, closed, address(4), 1, NOW, 0, NOW + 604800, b"test burn",
           tagged("6529.OutboxWithdraw.v1", escrow, 2, BOB, 15))
    account = address(0x19)
    deadline = NOW + 604800 + 86400
    append(1, system, policy, account, 2, 0, 604800, deadline, b"test proposal",
           tagged("6529.OutboxCall.v1", account, address(0x29), COUNTER_HASH,
                  0, 0, 100000, keccak(CALLDATA), 0))
    append(2, system, policy, account, 2, 0, 0, deadline, b"test cancellation",
           tagged("6529.OutboxVoid.v1", 2, 0, ids[2], 0))
    return dict(
        networkId=hx(NETWORK), destinationChainId=DESTINATION, height=100, timeMs=NOW * 1000,
        ruleVersion=19, testOnlyLineAdmission=True, assumedNetworkApproval=True,
        networkPolicy=POLICY, callData=hx(CALLDATA), entries=entries,
        later={**entries[2], **opening(ids, 2)}, events=events(ids),
    )


def events(ids):
    def log(line, block, signature, data, indexed=None):
        topics = [keccak(signature)]
        if indexed is not None:
            topics.append(words(indexed))
        topic_bytes = pack(">I", len(topics)) + b"".join(topics)
        encoded = pack(">HQI", line, block, 0) + topic_bytes + pack(">II", len(data), len(data)) + data
        account = address(line)
        leaf = commit("6529.EthEvent.v1", line, account, block, 0,
                      keccak(topic_bytes), len(data), keccak(data))
        return dict(line=line, address=hx(account), blockNumber=block, logIndex=0,
                    topics=list(map(hx, topics)), data=hx(data), encoded=hx(encoded), leaf=hx(leaf))

    deposited = b"Deposited(uint64,uint128,uint8,bytes32,uint64,address)"
    consumed = b"Consumed(address,uint64,bytes32,address)"
    burned = b"Burned(uint64,uint8,uint128,uint8,bytes32,address)"
    return dict(
        Deposited=log(4, 100, deposited, words(100, 2, ALICE, 50500, ALICE), 1),
        Consumed=log(1, 101, consumed, words(address(3), 0, ids[0], RELAYER)),
        Burned=log(3, 102, burned, words(2, 15, 2, BOB, BOB), 1),
        ConsumedWithdraw=log(1, 103, consumed, words(address(4), 1, ids[1], RELAYER)),
        SkippedDeposit=log(4, 104, deposited, words(10, 2, ALICE, 50504, ALICE), 2),
        DepositRefunded=log(4, 50506, b"DepositRefunded(uint256)", b"", 2),
    )


def verify(raw):
    """Require the complete canonical export, including lengths and JSON types."""
    expected = json.dumps(transcript(), indent=2, sort_keys=True) + "\n"
    if raw != expected.encode("ascii"):
        raise ValueError("Transcript differs from the independent Rule Set 19 reconstruction")
    return json.loads(raw)


def full_block_proofs(checked):
    """Open every entry against the final prefix, for a shared block consumer."""
    entries = checked["entries"]
    ids = [bytes.fromhex(row["entryId"][2:]) for row in entries]
    return [{**row, **opening(ids, row["index"])} for row in entries]


def decode_payload(entry):
    """Decode a checked dataHash preimage, including the CALL's previous deadline."""
    name, fields = {
        1: ("CALL", "address address bytes32 uint128 uint8 uint64 bytes32 uint64"),
        2: ("VOID", "uint64 uint64 bytes32 uint64"),
        3: ("MINT", "bytes32 uint64 address uint128"),
        4: ("WITHDRAW", "bytes32 uint64 address uint128"),
    }[entry["kind"]]
    payload = bytes.fromhex(entry["payload"][2:])
    values = decode(fields.split(), payload[32:])
    return name, [hx(v) if isinstance(v, bytes) else v for v in values]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, nargs="?", default=FIXTURE)
    parser.add_argument("--full-block", action="store_true", help="print all four proofs at count 4")
    args = parser.parse_args()
    result = verify(args.fixture.read_bytes())
    if args.full_block:
        print(json.dumps(full_block_proofs(result), indent=2))
        raise SystemExit(0)
    for row in result["entries"]:
        operation, fields = decode_payload(row)
        print(row["index"], operation, *fields)
    print("Matched 4 entries, 5 proofs and 6 Ethereum events under fixed test roots.")
