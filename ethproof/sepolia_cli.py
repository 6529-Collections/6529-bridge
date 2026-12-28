"""Build offline Sepolia receipt examples and compare with a local Validator.

All inputs are public fixtures. The proof file deliberately omits the expected
transaction hash, checkpoint and clock. The developer must obtain those
independently. The printed receipts convey no bridge authority.
"""

import argparse
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from eth_hash.auto import keccak

from . import _unique, sepolia, sepolia_receipts as calls
from . import sepolia_rotation as rotation
from . import sepolia_sample as sample
from .beacon import require
from .receipts import _proof_value, _rlp


def hx(b):
    return "0x" + b.hex()


def text(obj):
    return json.dumps(obj, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class Example:
    proof: dict
    expected: dict

    def arguments(self, file):
        return ["chain", "sepolia-receipt", "--proof", str(file), "--checkpoint", hx(rotation.START_ROOT),
                "--slot", str(rotation.START_SLOT), "--as-of", str(sample.AS_OF_SLOT),
                "--transaction", self.expected["transactionHash"], "--json"]


@lru_cache(maxsize=1)
def history():
    # The first verification uses the original checkpoint and checks every
    # receipt and its fee. The second uses an older committee and a later head.
    _, receipts = calls.verified()
    head = sample.verified().head
    witness = rotation._load()
    update, extension = sample._load()
    previous, paths = calls._load()
    linked = [hx(raw) for raw in extension + previous]
    beacon = dict(format="sepolia-receipt-v1", bootstrap=text(witness["bootstrap"]),
                  updates=[text(v) for v in witness["updates"] + [sepolia._load()["finality_update"]]],
                  finality=text(update))
    voters = int.from_bytes(bytes.fromhex(update["data"]["sync_aggregate"]["sync_committee_bits"][2:]),
                            "little").bit_count()
    return receipts, head, paths, linked, beacon, voters


def example(i):
    receipts, head, paths, linked, beacon, voters = history()
    number, index, digest = calls.CALLS[i]
    receipt = receipts[i]
    last = head.block_number - number
    encoded = bytes.fromhex(linked[last][2:])
    header = _rlp(encoded)
    tx_nodes, receipt_nodes, _ = paths[i]
    tx_path, rx_path = calls._nodes(tx_nodes), calls._nodes(receipt_nodes)
    tx = _proof_value(header[4], index, tx_path)
    rx = _proof_value(header[5], index, rx_path)
    require(keccak(tx).hex() == digest and tx[:1] == rx[:1] == b"\x02", "transaction type or identifier")
    proof = dict(**beacon, headers=linked[:last + 1], transactionIndex=index, transaction=hx(tx),
                 transactionProof=tx_path, receipt=hx(rx), receiptProof=rx_path)
    result = dict(format="verified-sepolia-receipt-v1", chainId=11155111, checkpoint=hx(rotation.START_ROOT),
                  checkpointSlot=rotation.START_SLOT, asOfSlot=sample.AS_OF_SLOT, finalizedSlot=head.slot,
                  finalizedRoot=hx(head.root), participants=voters, executionHead=hx(head.block_hash),
                  headNumber=head.block_number, headTimestamp=head.timestamp, blockNumber=number,
                  blockHash=hx(keccak(encoded)), timestamp=receipt.timestamp, transactionIndex=index,
                  transactionHash=hx(receipt.transaction_hash), logs=[
                      dict(address=hx(log.emitter), topics=[hx(t) for t in log.topics], data=hx(log.data))
                      for log in receipt.logs])
    return Example(proof, result)


def write_example(item, file):
    contents = text(item.proof).encode("ascii")
    require(len(contents) <= 8 * 1024 * 1024, "oversized example")
    with file.open("xb") as out:
        out.write(contents)
    return len(contents)


def export(directory):
    directory.mkdir(parents=True, exist_ok=False)
    for i in range(len(calls.CALLS)):
        case = example(i)
        file = directory / f"{i + 1:02d}.json"
        size = write_example(case, file)
        print(file.name, size, "bytes", case.expected["transactionHash"])


def run_command(binary, args, root, expected=None):
    result = subprocess.run([binary, *args], stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=60, cwd=root)
    if expected is None:
        require(result.returncode == 1 and not result.stdout, "wrong refusal or partial output")
    else:
        require(result.returncode == 0, "the Validator did not verify the example")
        report = json.loads(result.stdout.decode("utf8"), object_pairs_hook=_unique)
        require(report == expected, "the Validator reported different evidence")


def compare(binary):
    """Exercise the real command, including a second read and explicit rejections."""
    binary = binary.resolve(strict=True)
    with TemporaryDirectory() as scratch:
        root = Path(scratch)

        def run(args, expected=None):
            run_command(binary, args, root, expected)

        events = 0
        for i in range(len(calls.CALLS)):
            item, path = example(i), root / f"{i}.json"
            write_example(item, path)
            run(item.arguments(path), item.expected)
            events += len(item.expected["logs"])
        item = example(-1)
        args = item.arguments(root / f"{len(calls.CALLS)-1}.json")
        run(args, item.expected)
        for flag in ("--checkpoint", "--transaction"):
            wrong = args.copy()
            wrong[wrong.index(flag) + 1] = hx(bytes([9]) * 32)
            run(wrong)
        too_early = args.copy()
        too_early[too_early.index("--as-of") + 1] = str(sample.AS_OF_SLOT - 1)
        run(too_early)

        p = item.proof
        changes = dict(updates=p["updates"][1:], headers=p["headers"][:1] + p["headers"][2:],
                       transactionIndex=p["transactionIndex"] + 1, transaction=p["transaction"][:-2],
                       receipt=p["receipt"][:-2], transactionProof=p["transactionProof"][:-1],
                       receiptProof=p["receiptProof"][:-1], checkpoint=hx(rotation.START_ROOT))
        for key, value in changes.items():
            altered = Example({**p, key: value}, item.expected)
            path = root / f"wrong-{key}.json"
            write_example(altered, path)
            run(item.arguments(path))
    print(f"{len(calls.CALLS)} receipts, {events} logs, one repeat and {len(changes)+3} refusals matched.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--export", type=Path)
    modes.add_argument("--compare", type=Path)
    args = parser.parse_args()
    if args.export:
        export(args.export)
    else:
        compare(args.compare)
