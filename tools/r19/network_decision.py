"""Extract one executed NETWORK proposal from the independent synthetic Rule 19 replay.

These are state openings. The checked-network replay authenticates the test
checkpoint separately from the Rules 1 through 18 Validator histories.
Executed here means that the decision created a pending native CALL.
The fixture establishes no Ethereum execution or public deployment.

Decode the flat ABI as three bytes32 fields (block root, proposal ID, entry
ID), then six bytes fields (proposal proof, votes proof, outbox entry proof,
register proof, signed header and the 18 state words).
"""

import argparse
from hashlib import sha256
from struct import pack

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import HOUR, START, ZERO, h, hx, number
from finality.eth_input import params, single_tx
from finality.replay import NETWORK_FILE, replay
from finality.transactions import call_hash
from reader.codec import blob, check, parse

OUTPUT = NETWORK_FILE.parents[1] / "state" / "network-decision.abi"
HISTORY_SHA256 = "02e4f45882ef2b9cb1c1c7c661c8258d2e171c60ad38c000daf924c70bd4d5c6"
BLOCK = bytes.fromhex("ed7f6cb00b844dbd3aed343954f20c1566461e8712354eecc39e1dcb209423e9")
TYPES = ["bytes32"] * 3 + ["bytes"] * 6
OPENINGS = ("proposal", "networkVotes", "outboxEntry", "openRegister")


def app_record(proof, key, version, fields, words):
    """Open one application member, including the ProposalValue2 schema."""
    widths = {2: 4, 3: 8, 4: 8, 5: 8, 14: 8}
    compact = b"".join(word[-widths.get(i, 32):] for i, word in enumerate(words) if i)
    prefix = bytes.fromhex("411400010001") + fields + compact + b"\x01"
    check(proof.startswith(prefix), "state proof header")
    tree = proof[len(prefix):]
    top = tree[8:40]
    check(len(top) == 32 and h("AppStateRoot.v1", number(tree[:8]), top) == words[6], "application root")
    member = pack(">I", len(key)) + key + b"\x01"
    check(tree[40:].startswith(member), "member key")
    data = tree[40+len(member):]
    size = number(data[:4])
    value, path_proof = data[4:4+size], data[4+size:]
    check(4 <= size <= 4096 and len(value) == size and value[:4] == key[:2] + pack(">H", version),
          "record schema")
    depth, bitmap = number(path_proof[:2]), number(path_proof[4:36])
    count = number(path_proof[36:40])
    check(path_proof[2:4] == b"\x01\x00" and depth <= 256 and bitmap % (1 << (256-depth)) == 0
          and count == bitmap.bit_count() and len(path_proof) == 40 + 32*count, "membership encoding")
    path = h("StatePath.v1", key)
    current = h("StateLeaf.v1", path, keccak(value))
    cursor = 40
    for bit in range(256-depth, 256):
        sibling = ZERO
        if bitmap >> bit & 1:
            sibling = path_proof[cursor:cursor+32]
            check(sibling != ZERO, "empty sibling")
            cursor += 32
        pair = (sibling, current) if number(path) >> bit & 1 else (current, sibling)
        current = h("StateNode.v1", *pair)
    check(current == top, "membership path")
    return value


def expected_proposal(frames, roster, entry):
    """Match the stored representation to the paid proposal and its vote snapshot."""
    tx_id, creator, create = single_tx(frames, 440, "01080002")
    check(h("ObjectId.v1", tx_id, 0, 0x010b) == blob(entry["origin"]), "proposal ID")
    action = create[44:-8]
    # The stored action retains the calldata hash and empties the variable-size bytes.
    stored = action[:149] + bytes(4) + action[-24:]
    check(len(stored) == 177 and create[40:44] == bytes.fromhex("0d030001"), "CALL action")
    prefix = (bytes.fromhex("010b0002") + blob(entry["issuer"]) + creator + pack(">I", 19)
              + create[40:44] + call_hash(action) + pack(">I", len(stored)) + stored)
    snapshot = (b"\0" + blob(entry["policyHash"]) + pack(">I", roster["day"]) + blob(roster["top"])
                + pack(">QIQ", roster["w"], len(roster["entries"]), START + 440*HOUR) + create[32:40] + bytes(8))
    # EXECUTED, no member bits, one approval sum, all six seats, no marks.
    result = pack(">BHI", 2, 0, 1) + (540_000).to_bytes(16, "big") + pack(">IIQI", 6, 6, 540_000, 0)
    return prefix + snapshot + result


def expected_pending(entry):
    return (bytes.fromhex("0f010001") + bytes([entry["issuerKind"]]) + blob(entry["issuer"])
            + blob(entry["policyHash"]) + blob(entry["line"], 20) + pack(">QH", entry["seq"], entry["kind"])
            + blob(entry["dataHash"]) + pack(">QIQ", entry["notBefore"], entry["noticeSec"], entry["expiresAt"])
            + blob(entry["origin"]) + ZERO + blob(entry["entryId"]) + pack(">HQ", 2, 0))


def parts(history):
    # The bounded replay checks the separate Rule 19 test schedule, native votes,
    # consensus transitions, signed CALL and list commitments from its own anchor.
    answers = replay(history, checked_network=True)
    first = next((r for r in answers if r[1] >= 18), None)
    check(first == (26, 18, hx(BLOCK)), "decision finality")
    frames = {r["slot"]: r for r in history["blocks"]}
    row = frames[442]
    check(row["height"] == 18 and blob(row["root"]) == BLOCK, "decision block")
    check(frames[450]["height"] == first[0] and frames[450]["finalizedEpoch"] == 221, "observer")
    header, state = blob(row["header"], 468), blob(row["state"], 576)
    words = [state[i:i+32] for i in range(0, 576, 32)]
    proofs = [blob(history[k], None) for k in OPENINGS]
    fields = proofs[0][6:38]
    check(h("BlockRoot.v1", 1, keccak(state), fields) == BLOCK, "proof block")
    entry, = history["entries"]
    proposal = blob(entry["origin"])
    keys = [b"\x01\x0b" + proposal, b"\x01\x3d" + proposal, b"\x0f\x01" + bytes(8), b"\x0e\x06\x00\x02"]
    decision, votes, pending, line = [app_record(p, k, v, fields, words)
                                      for p, k, v in zip(proofs, keys, (2, 1, 1, 1), strict=True)]
    roster = history["rosters"][0]
    check(words[12] == blob(roster["root"]) and decision == expected_proposal(frames, roster, entry),
          "executed decision")
    check(votes == bytes.fromhex("013d0001000000013f"), "six direct approvals")
    check(words[15] == blob(entry["root"]) and pending == expected_pending(entry), "pending CALL")
    check(len(line) == 117 and line[4:59] == params(history)[0x1222][:55] and line[59] == 2
          and number(line[68:76]) == 32 and number(line[84:92]) == 0 and line[116] == 0, "live register")
    return (BLOCK, proposal, blob(entry["entryId"]), *proofs, header, state)


def fixture():
    data = NETWORK_FILE.read_bytes()
    check(sha256(data).hexdigest() == HISTORY_SHA256, "unexpected checked-network history")
    fields = parts(parse(data))
    body = encode(TYPES, fields)
    check(decode(TYPES, body) == fields, "noncanonical fixture")
    return body


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="create the fixture if missing")
    args = parser.parse_args()
    body = fixture()
    if args.write and not OUTPUT.exists():
        OUTPUT.parent.mkdir(exist_ok=True)
        with OUTPUT.open("xb") as out:
            out.write(body)
    check(OUTPUT.read_bytes() == body, "different NETWORK decision fixture")
    print(len(body), sha256(body).hexdigest())


if __name__ == "__main__":
    main()
