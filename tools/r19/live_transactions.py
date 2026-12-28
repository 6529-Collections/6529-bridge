"""Pack three native TransactionProof openings from one pinned synthetic replay.

Use checked_schedule.run_native_opening with the prooflive pin and --transaction
1767:0 --transaction 1804:0 --transaction 1845:0. This adapter checks the selected
rating fields. The native proof generator verifies the signed transactions. The
Solidity test authenticates the endpoint and verifies each opening.
"""

import argparse
from hashlib import sha256
from pathlib import Path
from struct import pack

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import blob, check, parse
from .native_relay import STATE, state


DIRECTORY = Path(__file__).resolve().parents[2] / "fixtures/r19/state"
PIN = DIRECTORY / "prooflive.pin.json"
LAYOUT = [STATE, "(bytes,bytes,bytes,bytes)[3]"]
PRINCIPAL = bytes.fromhex("f3744651484906864a7fac966ae12a306c44e4ab6dd28b3342817e4cb1b92d7a")
TARGET = bytes.fromhex("ad87ebe496a9a9c5d7b32b38868f0ce869ddc381d8182c4af984b19ea00e8204")
ART = keccak(keccak(b"6529.RepCategory.v1") + keccak(b"art"))
# Height, matter, category name, signed value, previous version, transaction ID.
RATINGS = [
    (1767, 2, b"", 27, 1439,
     "0x9213b8c54f45b1493b837162931c93c06538c2f08930c8d758f3ef3ac3b9de07"),
    (1804, 1, b"art", 17, 0,
     "0x10da2c80ef53a8e74fcb7bb605348dbf07e86c42969353f0841aed9b502dbfc6"),
    (1845, 2, b"", 36, 1767,
     "0xef5b25475b1df7acdfbb8160caefa640b077fbebc60d30195d159348771172cc"),
]


def opening(directory, pin, network, rating):
    height, matter, name, value, prior, tx_id = rating
    item = parse((directory / f"transaction-{height}-0-1855.json").read_bytes())
    check(item["target_height"] == pin["finalizedHeight"] and item["target_root"] == pin["finalizedRoot"],
          "wrong finalized checkpoint")
    check(item["tx_block_height"] == height and item["tx_rule_version"] == 7
          and item["tx_index"] == 0 and item["tx_id"] == tx_id, "wrong transaction")
    header = blob(item["tx_header"], None)
    check(header[4:36] == network and header[48:56] == pack(">Q", height), "wrong block")
    signed = blob(item["tx_signed"], 346 + len(name))
    category = ART if name else bytes(32)
    expected = (pack(">HHBB", 0x0701, 1, matter, 1) + TARGET + category + pack(">I", len(name))
                + name + pack(">qQ", value, prior))
    check(signed[4:36] == network and signed[40:72] == PRINCIPAL and signed[177:-79] == expected,
          "unexpected signed rating")
    signatures = keccak(signed[-79:])
    included = blob(item["tx_inclusion"], None)
    paired = blob(item["tx_paired"], None)
    check(included[:2] == b"\x01\x02" and paired[:2] == b"\x01\x03" and included[2:] == paired[2:len(included)],
          "opening kind or common paths differ")
    check(included[6:38] == signatures == blob(item["tx_signatures_hash"]), "signature commitment mismatch")
    return blob(item["tx_ancestry"], None), header, included, paired


def build(directory):
    pin = parse(PIN.read_bytes())
    record = (directory / "record.bin").read_bytes()
    check(pin["height"] == 1871 and pin["finalizedHeight"] == 1855
          and sha256(record).hexdigest() == pin["recordSha256"], "different finalized record")
    fields = state("0x" + record[-576:].hex())
    check(fields[2] == 1855 and record[16:48] == blob(pin["finalizedRoot"]), "wrong record height or root")
    proofs = [opening(directory, pin, fields[0], rating) for rating in RATINGS]
    return encode(LAYOUT, [fields, proofs])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, default=DIRECTORY / "prooflive-transactions.abi")
    args = parser.parse_args()
    data = build(args.directory)
    if args.output.exists():
        check(args.output.read_bytes() == data, "existing fixture differs")
    else:
        with args.output.open("xb") as file:
            file.write(data)
    print(len(data), sha256(data).hexdigest())
