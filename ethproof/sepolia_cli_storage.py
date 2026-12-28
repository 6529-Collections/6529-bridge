"""Reconstruct EIP-1186 replies for a local Validator using checked Sepolia paths."""

import argparse
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from reader.codec import parse, word
from . import sepolia, sepolia_receipts as calls, sepolia_rotation as rotation, sepolia_storage as storage
from .beacon import require
from .sepolia_cli import hx, run_command, text, write_example


@dataclass(frozen=True)
class Example:
    proof: dict
    expected: dict

    def arguments(self, path):
        e = self.expected
        keys = [v for slot in e["storage"] for v in ("--key", slot["key"])]
        if not keys:
            keys = ["--code-only"]
        return ["chain", "sepolia-storage", "--proof", str(path), "--checkpoint", hx(rotation.START_ROOT),
                "--slot", str(rotation.START_SLOT), "--as-of", str(sepolia.AS_OF_SLOT),
                "--block", e["blockHash"], "--contract", e["contract"], "--code-hash", e["codeHash"],
                *keys, "--json"]


def examples():
    state, head = rotation.replay()
    original, readings = storage.verified()
    require(original == head and state.head.root == head.root, "different finality paths")
    initial = rotation._load()
    last = sepolia._load()["finality_update"]
    headers, _ = calls._load()
    common = dict(format="sepolia-storage-v1", header=hx(headers[0]), bootstrap=text(initial["bootstrap"]),
                  updates=[text(e) for e in initial["updates"]], finality=text(last))
    voters = int.from_bytes(bytes.fromhex(last["data"]["sync_aggregate"]["sync_committee_bits"][2:]),
                            "little").bit_count()
    entries = parse(storage.PATH.read_bytes())
    feed = [2, 3, 9, 10] + [storage.slot_for(r.root) + i for r in readings for i in (0, 4)]
    for address, slots in [(storage.STREAM, feed), (storage.FRESH, [0, 1]), (storage.READER, [])]:
        raw = entries[address]
        expected = storage.account(head.state_root, address, raw, slots)
        account = storage.inclusion(head.state_root, bytes.fromhex(address[2:]), raw["account"])
        code = "0x" + storage.CODE[address]
        paths = [dict(key=hx(word(k)), value=hex(int.from_bytes(expected[k], "big")), proof=raw["storage"][str(k)])
                 for k in slots]
        response = dict(address=address, codeHash=code, storageHash=hx(account[2]), accountProof=raw["account"],
                        nonce=hex(int.from_bytes(account[0], "big")), balance=hex(int.from_bytes(account[1], "big")),
                        storageProof=paths)
        outcome = dict(format="verified-sepolia-storage-v1", chainId=11155111, checkpoint=hx(rotation.START_ROOT),
                       checkpointSlot=rotation.START_SLOT, asOfSlot=sepolia.AS_OF_SLOT, finalizedSlot=head.slot,
                       finalizedRoot=hx(head.root), participants=voters, blockNumber=head.block_number,
                       blockHash=hx(head.block_hash), timestamp=head.timestamp, stateRoot=hx(head.state_root),
                       contract=address, codeHash=code,
                       storage=[dict(key=hx(word(k)), value=hx(expected[k]), present=True) for k in slots])
        yield Example(dict(**common, account=response), outcome)


def compare(binary):
    binary = binary.resolve(strict=True)
    counts = []
    with TemporaryDirectory() as scratch:
        root = Path(scratch)
        for i, item in enumerate(examples()):
            path = root / f"contract-{i}.json"
            write_example(item, path)
            args = item.arguments(path)
            run_command(binary, args, root, item.expected)
            counts.append(len(item.expected["storage"]))
            for flag, length in [("--block", 32), ("--contract", 20), ("--code-hash", 32)]:
                wrong = args.copy()
                wrong[wrong.index(flag) + 1] = hx(bytes([7]) * length)
                run_command(binary, wrong, root)
            if counts[-1]:
                wrong = args.copy()
                wrong[wrong.index("--key") + 1] = hx(bytes([7]) * 32)
                run_command(binary, wrong, root)
                raw = item.proof["account"]
                slots = list(raw["storageProof"])
                slots[0] = {**slots[0], "value": "0x0"}
                altered = Example({**item.proof, "account": {**raw, "storageProof": slots}}, item.expected)
                path = root / f"altered-{i}.json"
                write_example(altered, path)
                run_command(binary, item.arguments(path), root)
    require(counts == [10, 2, 0], "incomplete state check")
    print("3 account proofs, 12 storage words and 13 refusals matched.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--export", type=Path)
    modes.add_argument("--compare", type=Path)
    args = parser.parse_args()
    if args.export:
        args.export.mkdir(parents=True, exist_ok=False)
        for i, item in enumerate(examples()):
            path = args.export / f"contract-{i}.json"
            size = write_example(item, path)
            print(path.name, size, "bytes")
            print("validator", " ".join(item.arguments(path.name)))
    else:
        compare(args.compare)
