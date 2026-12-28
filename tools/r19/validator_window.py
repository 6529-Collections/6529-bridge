"""Verify a local Validator checkpoint sequence and its supplemental test votes.

Six synthetic seats and the first finalized root are externally pinned. No
production schedule, native voting proof or authorization over assets.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from identity.verify import h, member, n, w
from reader.codec import check
from .certified_standing import FEED
from .sepolia import raw
from .sync_signer import reference

DOMAIN = keccak(b"6529.Local.ValidatorWindow.leanXMSS.160.v1")
START = "(bytes32,bytes32,uint64,uint64,uint64,bytes32[6],bytes[6])"
FRAME = "(bytes,bytes,bytes,bytes,bytes[4],bytes)"
FINALITY = bytes.fromhex("0c1a")
COUNT = 8
GAP = 8


@dataclass(frozen=True)
class Record:
    network: bytes
    root: bytes
    epoch: int
    rule: int
    slot: int
    height: int
    native_ms: int
    fields: bytes
    words: tuple[bytes, ...]
    proposer: bytes
    signature: bytes

    def value(self, key, proof):
        return member("0x" + proof.hex(), self.fields, self.words, key)


def parse_record(data, expected_network):
    """Check the public Validator Record::encode layout, without trusting extra metadata."""
    check(type(data) is bytes and 1042 <= len(data) <= 1242, "record length")
    epoch, stamp, root = n(data[:8]), n(data[8:16]), data[16:48]
    header = data[48:-576]
    words = tuple(data[i:i+32] for i in range(len(data) - 576, len(data), 32))
    check(header[:4] == bytes.fromhex("41010001") and len(header) == 418 + 25 * n(header[318:322]),
          "header framing")
    network, rule, slot, height = header[4:36], n(header[36:40]), n(header[40:48]), n(header[48:56])
    check(network == expected_network and any(network) and any(root), "wrong source")
    check(0 < epoch < 2**64 and 0 < height <= slot and stamp > 0 and 1 <= rule <= 18, "outside devnet")
    check(words[:5] == (keccak(b"6529.State.v2"), network, w(rule), w(height), w(stamp))
          and n(words[5]) <= epoch and n(words[14]) < 2**64, "wrong state words")
    commitment = keccak(data[-576:])
    check(header[216:248] == commitment, "wrong commitment")
    fields = h("6529.BlockHeaderFields.v1", network, w(rule), w(slot), w(height), header[56:88],
               header[88:120], keccak(header[120:216]), header[248:280], header[280:312],
               w(n(header[312:316])), w(n(header[316:318])), keccak(header[318:-96]))
    check(root == h("6529.BlockRoot.v1", w(1), commitment, fields), "wrong block")
    return Record(network, root, epoch, rule, slot, height, stamp, fields, words, header[88:120], header[-96:])


def pin(start):
    network, root, epoch, height, zero, ids, keys = start
    check(any(network) and any(root) and epoch > 0 and height > 0 and zero > 0, "invalid starting block")
    check(len(ids) == len(set(ids)) == 6 and all(map(any, ids)) and list(ids) == sorted(ids), "bad seat order")
    check(len(keys) == len(set(keys)) == 6 and all(len(k) == 40 and any(k) for k in keys), "bad keys")
    return keccak(encode([START], [start]))


def duty(start, previous, leaf, encoded):
    check(type(leaf) is int and 0 <= leaf < COUNT, "invalid duty")
    block = parse_record(encoded, start[0])
    epoch = start[2] + GAP * (leaf + 1)
    check(block.epoch == epoch and (epoch - 1) * 8 < block.slot <= epoch * 8
          and n(block.words[5]) == block.slot // 8, "wrong epoch")
    check(block.rule == 1 + block.slot // 288 and block.native_ms == start[4] + block.slot * 300000,
          "wrong clock or rule")
    check(block.proposer in start[5] and any(previous), "wrong proposer or previous block")
    digest = keccak(encode(["bytes32", "uint256", "address", "bytes32", "bytes32", "bytes32"],
                           [DOMAIN, 31337, FEED, pin(start), previous, keccak(encoded)]))
    return block, epoch.to_bytes(8, "big") + digest


def past(block, proof):
    """Earlier checkpoint committed by the native Finality state record."""
    f = block.value(FINALITY, proof)
    check(len(f) == 145, "wrong finality record")
    return n(f[81:89]), f[89:121]


def linked(previous, block, proofs):
    """Reconstruct every intermediate block root from its compact CE state."""
    check(len(proofs) == GAP // 2, "missing finality proof")
    cursor = block.root
    for index, proof in enumerate(proofs, 1):
        check(546 <= len(proof) <= 24000 and proof[:6] == bytes.fromhex("411400010001"), "proof layout")
        fields = proof[6:38]
        words = [keccak(b"6529.State.v2")]
        offset = 38
        for i in range(1, 18):
            size = {2: 4, 3: 8, 4: 8, 5: 8, 14: 8}.get(i, 32)
            words.append(proof[offset:offset + size].rjust(32, b"\0"))
            offset += size
        check(offset == 458 and words[1] == block.network, "wrong state network")
        state = keccak(b"".join(words))
        check(cursor == h("6529.BlockRoot.v1", w(1), state, fields), "wrong intermediate block")
        f = member("0x" + proof.hex(), fields, words, FINALITY)
        check(len(f) == 145 and n(f[81:89]) == block.epoch - 2 * index, "wrong finality epoch")
        cursor = f[89:121]
    check(cursor == previous, "disconnected history")


def verify(xmss, data, expected):
    """Check all links and supplemental votes. Solidity also verifies proposer BLS."""
    types = [START, FRAME + "[8]"]
    start, frames = decode(types, data)
    check(pin(start) == expected and encode(types, [start, frames]) == data, "wrong starting record or encoding")
    previous, height = start[1], start[3]
    for leaf, (record, pubkey, point, signature, links, shares) in enumerate(frames):
        block, message = duty(start, previous, leaf, record)
        check(block.height > height, "wrong sequence")
        linked(previous, block, links)
        check(block.proposer == h("6529.KeyId.v1", w(4), keccak(pubkey))
              and len(pubkey) == 48 and len(point) == 96 and len(signature) == 192, "wrong proposer")
        check(len(shares) == 6 * 2264, "missing signer")
        for i, key in enumerate(start[6]):
            share = shares[i * 2264:(i + 1) * 2264]
            check(n(share[:4]) == leaf and xmss.verify(key, message, share), "wrong scheduled signature")
        previous, height = block.root, block.height
    return previous


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("pin")
    args = parser.parse_args()
    print("Final supplemental checkpoint", verify(reference(args.reference), args.fixture.read_bytes(), raw(args.pin)).hex())
