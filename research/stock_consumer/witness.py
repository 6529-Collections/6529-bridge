"""Independent wallet and address proofs for the three retained day-365 endpoints."""

from hashlib import sha256

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, parse
from tools.r19.local_record import FINALITY, decode_bundle
from tools.r19.state_fixture import verify_absent
from tools.r19.wallet_observer import RESULT, _inputs

WALLET = bytes.fromhex("1c9c1ab88b8b67cd9ce0a4fd5060ef114c4831c0")
DAY = 21110
EPOCHS = (131400, 131403, 131406)
PROOFS = "(bytes,bytes,(bytes32,uint64,uint64,uint8),uint32,bytes32[])"
ADDRESS = b"\x01\x02" + WALLET


def fingerprint(data):
    return sha256(data).hexdigest()


def load(folder, accepted):
    epoch = accepted[3]
    check(epoch in EPOCHS, "different stock endpoint")
    standing = (folder / f"day-{epoch}.json").read_bytes()
    snapshot = parse(standing)
    args, expected, info = _inputs(snapshot, folder, WALLET, accepted)
    check(expected[0] == DAY and expected[2][1:] == (1, 1, 1), "unexpected daily leaf")
    evidence = (folder / f"binding-{epoch}.json").read_bytes()
    bundle = decode_bundle(evidence, (FINALITY, ADDRESS), accepted[0])
    check(
        bundle.block.root == accepted[1]
        and fingerprint(bundle.record) == info["recordSha256"]
        and bundle.proofs[1][2] is None,
        "different checkpoint or occupied binding",
    )
    proof = bundle.proofs[1][1]
    verify_absent(bundle.block, ADDRESS, proof)
    return (
        snapshot,
        info,
        {
            "dayFile": fingerprint(standing),
            "bindingFile": fingerprint(evidence),
            "bindingSha256": fingerprint(proof),
            "bound": False,
            "principal": None,
            "nic": None,
        },
        args,
        expected,
        proof,
    )


def call(name, types, values):
    sig = name + "(" + ",".join(types) + ")"
    return keccak(sig.encode())[:4] + encode(types, values)


def calls(bundle, previous):
    _, _, _, args, expected, proof = bundle
    root, wallet, path = args
    selection = ["bytes32", "address", PROOFS]
    identity = ["bytes32", "address", "bytes[2]"]
    return {
        "tdh": (call("walletTdh", selection, args), encode(RESULT, expected), None),
        "binding": (
            call("identity", identity, [root, wallet, [proof, b""]]),
            encode(["bytes32", "bool"], [bytes(32), False]),
            None,
        ),
        "wrongRoot": (
            call("walletTdh", selection, [previous, wallet, path]),
            None,
            "WrongSnapshot()",
        ),
        "unusedProof": (
            call("identity", identity, [root, wallet, [proof, path[0]]]),
            None,
            "WrongQuery()",
        ),
    }
