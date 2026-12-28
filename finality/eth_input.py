"""Ethereum input commitments in the signed local rehearsal blocks."""

from struct import unpack

from eth_hash.auto import keccak
import rlp
from trie import HexaryTrie

from .codec import NETWORK, check, h, number, raw, root, verify
from .transactions import input_fields

CHAIN = 31337
EMPTY_TRIE = keccak(rlp.encode(b""))
NO_EVENTS = root("EthEvents.v1", [])


def params(data):
    values = {}
    for row in data["rules"]["schedule"]:
        encoded = raw(row["params"], None)
        offset = 8
        for _ in range(number(encoded[4:8])):
            key, size = unpack(">HI", encoded[offset:offset+6])
            offset += 6
            values[key] = encoded[offset:offset+size]
            offset += size
        check(offset == len(encoded), "parameters")
    return values


def eth_head(item, roster, *, expected_block=32, expected_events=NO_EVENTS):
    fields = unpack(">HQ32s32s32sQ32sIBIB96s", raw(item, 252))
    kind, block, digest, state, receipts, timestamp, events, day, source, size, bits, signature = fields
    check((kind, block, day, source, size, bits) == (4, expected_block, roster["day"], 1, 1, 63),
          "Ethereum head")
    check(len(roster["entries"]) == 6 and roster["x"] == roster["w"] > 0, "Ethereum signers")
    check(events == expected_events, "Ethereum events")
    leaf = h("EthHead.v1", block, digest, state, receipts, timestamp)
    attest = h("EthAttestRoot.v1", leaf, events)
    verify(roster["entries"], h("EthAttest.v1", NETWORK, CHAIN, day, attest, source), signature)
    return state, leaf


def input_root(head, sequence, items, delivered):
    return h("EthInput.v2", head, sequence, root("EthItemAcc.v1", items), delivered)


def paid_tx(tx, operation):
    encoded = raw(tx["encoded"], None)
    check(tx["feePaid"] > 0 and tx["ruUsed"] > 0 and encoded[177:181] == bytes.fromhex(operation),
          "paid transaction")
    return raw(tx["id"]), encoded[73:105], encoded[181:-79]


def single_tx(rows, slot, operation):
    tx, = rows[slot]["txs"]
    return paid_tx(tx, operation)


def check_accounts(rows, states, roster, rules, lines, until):
    # Build the exact synthetic account trie from the scheduled code hashes.
    state, leaf = eth_head(rows[436]["system"][0], roster)
    first = h("EthItem.v1", 1, leaf, NO_EVENTS, 0)
    eth_input = input_root(leaf, 1, [first], 0)
    check(all(states[s][11] == eth_input for s in range(436, until)), "Ethereum input")
    trie = HexaryTrie(db={})
    for index, role, share in lines:
        line = rules[0x1220+index]
        check(line[:20] == bytes([index])*20 and line[52:] == bytes([role, 1, share]) + bytes(8),
              "Ethereum line")
        trie[keccak(line[:20])] = rlp.encode([1, 0, EMPTY_TRIE, line[20:52]])
    check(trie.root_hash == state, "Ethereum state root")
    txs = rows[437]["txs"]
    check(len(txs) == len(lines), "account proof count")
    for tx, (index, _, _) in zip(txs, lines):
        _, _, body = paid_tx(tx, "0d020001")
        line, address, nodes = input_fields(body)
        check(line == index and address == rules[0x1220+line][:20] and
              nodes == [rlp.encode(n) for n in trie.get_proof(keccak(address))], "account proof")
    return first
