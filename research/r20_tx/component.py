"""Check four signed NETWORK transactions from the sealed local action component.

This fixture supplies neither signed blocks nor a finality history. Its result
codes and charges are recorded outputs of the native component test.
"""

import argparse
import json
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
from struct import unpack

from eth_abi import encode
from eth_hash.auto import keccak

from finality.codec import check, h, hx, number, raw
from finality.transactions import struct_hash, typed_digest
from identity.verify import recover

FIXTURE = "ee3163c1d6b04b947c1794ddebeecab2e7183d38dd7511f8ad5ccc7233171f27"
PACKET = "45f2fb37c71948860b1f77eb3a6a94a00d37bbbbe0bcae79d300b020d8bef00f"
ACTION = (
    "OutboundAuthorizeBody(uint64 destinationChainId,address receiver,bytes32 actionType,"
    "bytes32 payloadHash,uint64 validFromMs,uint64 validUntilMs)"
)
APPROVAL = (
    "ApproveOutbound(bytes32 proposalId,bytes32 account,uint16 opType,uint16 opVersion,"
    "OutboundAuthorizeBody action,uint64 expiresAt)"
)


def approval(network, proposal, create, approve, action_hash):
    authority, expiry, op, version = unpack(">32sQHH", create[:44])
    check(
        authority == h("SystemAccount.v1", keccak(b"NETWORK"))
        and (op, version) == (0x0D20, 1),
        "different proposal action",
    )
    chain, receiver, kind, payload, start, end = unpack(">Q20s32s32sQQ", create[44:152])
    check(
        struct_hash(ACTION, chain, receiver.rjust(32, b"\0"), kind, payload, start, end)
        == action_hash,
        "different action digest",
    )
    message = struct_hash(
        APPROVAL + ACTION, proposal, authority, op, version, action_hash, expiry
    )
    digest = typed_digest(network, message)
    ref, entries, form, account, count, index, size, sig, extra = unpack(
        ">32sIB32sIII65sI", approve
    )
    check(
        ref == proposal
        and (entries, form, count, index, size, extra) == (1, 1, 1, 0, 65, 0),
        "different direct approval",
    )
    check(recover(digest, sig).rjust(32, b"\0") == account, "different approval signer")
    return digest


def component(data):
    check(sha256(data).hexdigest() == FIXTURE, "different action component")
    fixture = json.loads(data)
    before, issued, repeated = fixture["openings"]
    network = raw(issued["network"])
    rows = fixture["tx"]
    check(
        [r["op"] for r in rows] == [0x0108, 0x0109, 0x010C, 0x010C], "wrong operations"
    )
    check(
        [r["resultCode"] for r in rows] == [0, 0, 0, 0x2208], "different native results"
    )
    packet, bodies = [], []
    for i, row in enumerate(rows):
        item = raw(row["signedCE"], None)
        sigs = raw(row["sigCE"], 79)
        tx_id = raw(row["txId"])
        check(
            item[4:36] == network
            and item.endswith(sigs)
            and raw(row["sigHash"]) == keccak(sigs),
            "different signature list",
        )
        check(
            unpack(">HH", item[177:181]) == (row["op"], 2) and row["version"] == 2,
            "different operation",
        )
        check(
            tx_id == raw(row["eip712Digest"])
            and recover(tx_id, sigs[10:75]).rjust(32, b"\0")
            == item[73:105]
            == raw(row["actor"]),
            "different wallet signer",
        )
        check(
            row["height"] == i + 10
            and row["nonce"] == number(item[110:118]) == i
            and number(item[118:126]) == row["timeMs"] < number(item[126:134]),
            "different nonce or clock",
        )
        check(
            0 < row["work"] <= number(item[153:161])
            and 0 < int(row["charged"]) <= number(item[137:153]),
            "native work or fee beyond the signed limit",
        )
        bodies.append(item[181:-79])
        packet.append((item, network, tx_id, sigs, h("TxLeaf.v1", tx_id, keccak(sigs))))

    proposal = h("ObjectId.v1", packet[0][2], 0, 0x010B)
    check(
        proposal == raw(issued["proposalId"]) == bodies[2] == bodies[3]
        and packet[2][2] != packet[3][2],
        "expected a second signed execute for the same proposal",
    )
    check(bodies[0][44:152] == raw(issued["actionCE"], 108), "different nested action")
    digest = approval(
        network, proposal, bodies[0], bodies[1], raw(issued["actionHash"])
    )
    check(digest == raw(fixture["approvalDigest"]), "different approval digest")
    check(
        before["value"] is None
        and raw(issued["value"], 280) == raw(repeated["value"], 280)
        and issued["appRoot"] != repeated["appRoot"]
        and rows[3]["charged"] == "218560000000000000"
        and rows[3]["written"] == 0,
        "different replay result",
    )
    encoded = encode(["(bytes,bytes32,bytes32,bytes,bytes32)[]"], [packet])
    check(sha256(encoded).hexdigest() == PACKET, "different Solidity vector")
    return encoded, {
        "scope": fixture["scope"],
        "fixtureSha256": FIXTURE,
        "packetSha256": PACKET,
        "proposal": hx(proposal),
        "approvalDigest": hx(digest),
        "txLeaves": [hx(p[-1]) for p in packet],
        "recordedCharges": [row["charged"] for row in rows],
        "totalCharged": str(sum(int(row["charged"]) for row in rows)),
        "repeatCode": rows[3]["resultCode"],
        "repeatWritten": rows[3]["written"],
    }


def run(source, output):
    packet, report = component(source.read_bytes())
    here = Path(__file__).resolve().parent
    output = output.resolve()
    output.mkdir()
    for subdir in ("src", "test", "fixtures"):
        (output / subdir).mkdir()
    shutil.copyfile(here.parents[1] / "foundry.toml", output / "foundry.toml")
    shutil.copyfile(here / "R20Tx.sol", output / "src/R20Tx.sol")
    shutil.copyfile(here / "Component.t.sol.inc", output / "test/Component.t.sol")
    (output / "fixtures/items.abi").write_bytes(packet)
    subprocess.run(
        ["forge", "test", "--offline", "-j", "2", "--root", str(output), "-vv"],
        cwd=output,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("fresh_directory", type=Path)
    args = parser.parse_args()
    run(args.fixture, args.fresh_directory)
