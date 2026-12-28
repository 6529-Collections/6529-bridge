"""Recover the public Sepolia pilot's three observations at a finalized block.

First authenticate the Ethereum execution state root with the Sepolia
light client. Then open the three deployed accounts and their exact storage
slots. Finally check the synthetic wallet and its ratings from the existing
Rule 19 fixture against the checkpoint roots in that storage. This is one
historical test profile, with no live authorization or write path.
"""

from dataclasses import dataclass

from eth_abi import decode, encode
from eth_hash.auto import keccak
import rlp
from trie import HexaryTrie
from trie.exceptions import InvalidNode, MissingTraversalNode, MissingTrieNode

from reader.codec import array, blob, check, fields, parse, word
from identity.verify import h, member, n
from tools.r19.certified_standing import APP, FIXTURE, HISTORY
from tools.r19.sepolia import ROOT
from .sepolia import finalized_block

PATH = ROOT / "fixtures/r19/sepolia-state.json"
FRESH = "0xdabc784acf30035a23aeaa9f52e69ac4c42ed3f0"
STREAM = "0xee9007523e856838716b1625321c1d615b003047"
READER = "0x841d5fb8cb0d8a24ce7efc065f174a41da2510e8"
CODE = {
    FRESH: "72c24045b2f298b1e0f9dbe9d9e7c16ec0249648c37dd3c0829879805aeea0a4",
    STREAM: "7b63738185faa1e9a634cf9c535f283f5a5a13e0ee67f7c50e22d5268dcc6b70",
    READER: "94601623ed2f3c3bf085a67415787a1b66e8323db719093a60ba1f490dac70d3",
}
WALLET = bytes.fromhex("5c1300ed5c1b87e373c74c59140477bd23663251")
START = 1_798_022_736
MAX_AGE = 180
REPLAY = ["bytes32[47]", "(uint64,address,bytes)[]"]
CERTIFY = ["bytes32", "bytes32[18]", "(bytes32[6],bytes32[6],uint8,bytes)"]
OBSERVE = ["bytes32", "(bytes,bytes,bytes)", "bytes", "(bytes,bytes,(bytes32,uint64,uint64,uint8),uint32,bytes32[])"]


@dataclass(frozen=True)
class Observation:
    root: bytes
    height: int
    scheduled: int
    accepted: int
    principal: bytes
    rating: int
    raters: int


def inclusion(root, key, nodes):
    """Require a positive, complete path in exactly the supplied order."""
    encoded = [blob(row, None, limit=1024) for row in array(nodes, 1, 65)]
    try:
        trie = HexaryTrie({keccak(row): row for row in encoded}, root_hash=root)
        path = trie.get_proof(keccak(key))
        check([rlp.encode(p) for p in path] == encoded, "unexpected trie path")
        data = trie.get(keccak(key))
        check(data, "expected positive storage")
        result = rlp.decode(data, strict=True)
        check(rlp.encode(result) == data, "unexpected storage encoding")
        return result
    except (MissingTrieNode, MissingTraversalNode, InvalidNode, KeyError, RecursionError,
            rlp.DecodingError, IndexError, OverflowError) as exc:
        raise ValueError("invalid state path") from exc


def account(state_root, address, proof, slots):
    fields(proof, "account storage")
    row = inclusion(state_root, blob(address, 20), proof["account"])
    check(type(row) is list and len(row) == 4 and len(row[2]) == 32 and
          row[3] == bytes.fromhex(CODE[address]), "wrong deployment")
    paths = proof["storage"]
    check(type(paths) is dict and set(paths) == {str(k) for k in slots}, "different storage keys")
    answer = {}
    for k in slots:
        value = inclusion(row[2], word(k), paths[str(k)])
        check(type(value) is bytes and 0 < len(value) <= 32 and value[0], "unexpected storage integer")
        answer[k] = value.rjust(32, b"\x00")
    return answer


def payload(action, name, types):
    _, target, body = action
    selector = keccak((name + "(" + ",".join(types) + ")").encode())[:4]
    check(blob(target, 20) == APP and body[:4] == selector, "unexpected reference action")
    args = decode(types, body[4:])
    check(encode(types, args) == body[4:], "wrong action encoding")
    return args


def slot_for(root):
    # CheckpointReplay.observed is mapping(bytes32 => Observation) in slot 16.
    return n(keccak(root + word(16)))


def opening(root, store, certify, observation):
    k = slot_for(root)
    r, words, _ = payload(certify, "certify", CERTIFY)
    r2, proofs, _, _ = payload(observation, "observe", OBSERVE)
    commitment = keccak(b"".join(words))
    header_fields = proofs[0][6:38]
    check(root == r == r2 == h("6529.BlockRoot.v1", word(1), commitment, header_fields)
          and commitment == store[k], "different committed block")
    packed = store[k + 4]
    version, accepted = n(packed[:8]), n(packed[8:16])
    native, height = n(packed[16:24]), n(packed[24:])
    check(accepted > 0 and version == 19 and words[:5] ==
          (keccak(b"6529.State.v2"), bytes([7]) * 32, word(19), word(height), word(native)),
          "wrong checkpoint metadata")
    slot, remainder = divmod(native - 20769 * 86400000, 3600000)
    check(not remainder and 432 <= slot <= 478 and height == slot - 424, "different source schedule")
    scheduled = START + 8 * (slot - 432)
    check(scheduled <= accepted, "future observation")
    binding = member("0x" + proofs[0].hex(), header_fields, words, b"\x01\x02" + WALLET)
    check(len(binding) == 70 and any(binding[:32]), "wrong wallet binding")
    principal = binding[:32]
    identity = member("0x" + proofs[1].hex(), header_fields, words, b"\x01\x01" + principal)
    check(len(identity) >= 56 and identity[1] == 1, "expected active principal")
    rating_key = b"\x07\x04\x01" + principal + b"\x02" + bytes(32)
    rating = member("0x" + proofs[2].hex(), header_fields, words, rating_key)
    check(len(rating) == 24, "missing rating")
    return Observation(root, height, scheduled, accepted, principal,
                       int.from_bytes(rating[:16], "big", signed=True), n(rating[16:]))


def read_at(block, witnesses, replay):
    check(block.block_number == 12396413, "wrong historical block")
    fields(witnesses, " ".join(CODE))
    check(keccak(b"".join(replay[0])) == HISTORY and len(replay[1]) == 18, "wrong branch")
    roots, steps = replay
    points = [(roots[index], i) for index, i in [(4, 5), (28, 13), (38, 17)]]
    slots = [2, 3, 9, 10] + [slot_for(root) + i for root, _ in points for i in (0, 4)]
    feed = account(block.state_root, STREAM, witnesses[STREAM], slots)
    app = account(block.state_root, FRESH, witnesses[FRESH], (0, 1))
    account(block.state_root, READER, witnesses[READER], ())
    items = [opening(root, feed, steps[i - 1], steps[i]) for root, i in points]
    check(len({row.principal for row in items}) == 1 and
          all(row.accepted <= block.timestamp for row in items), "inconsistent snapshot")
    last = items[-1]
    check(feed[2] == word(54) and feed[3] == roots[-1] and feed[9] == word(235)
          and feed[10] == last.root == app[0], "wrong latest root")
    packed = app[1]
    check(int.from_bytes(packed[:16], "big", signed=True) == last.rating and
          n(packed[16:24]) == last.scheduled and n(packed[24:]) == last.height,
          "application disagrees with final observation")
    return items


def verified():
    block = finalized_block()
    return block, read_at(block, parse(PATH.read_bytes()), decode(REPLAY, FIXTURE.read_bytes()))


if __name__ == "__main__":
    anchor, readings = verified()
    print("Sepolia block", anchor.block_number, "with three account and twelve storage proofs")
    for item in readings:
        print("Source height", item.height, "historical NIC", item.rating, "raters", item.raters,
              "age when checkpoint accepted", item.accepted - item.scheduled)
    age = anchor.timestamp - readings[-1].scheduled
    print("Age at this block", age, "seconds", "expired" if age > MAX_AGE else "within test lifetime")
