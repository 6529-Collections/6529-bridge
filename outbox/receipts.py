"""Synthetic type-2 receipts for the two independent Forge return traces."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess

import rlp
from eth_hash.auto import keccak
from trie import HexaryTrie

from ethproof import TEST_ANCHOR, TEST_SLOT, verify
from ethproof.beacon import require
from ethproof.fixtures import _bloom, make_chain
from ethproof.historical import parse_logs
from ethproof.receipts import receipt_log

ROOT = Path(__file__).resolve().parents[1]
TEST = "test/r19/ReturnEvents.t.sol"
CAPTURES = ROOT / "fixtures/r19/return-events"
# (Forge block number, local timestamp, log count before address filtering).
GATEWAY = [(100, 1800000000, 3), (101, 1800604788, 3), (102, 1800604800, 2)]
ESCROW = [(99, 1800001200, 3), (100, 1800001212, 1), (101, 1800002000, 0), (102, 1800002012, 2)]
ZERO = bytes(32)
# Fixed synthetic header chains for the reviewed Forge traces.
TIPS = {
    "gateway": "0xabe9b29cd13feaad7462a924699d2fd32e3586e3c434966605e42738e0a830b1",
    "escrow": "0xab0083a5ae871e36284189776b30135bd81857e69ccf7b7ed8b36bfef8a688c2",
}


def hx(data):
    return "0x" + data.hex()


def ordered_trie(items):
    trie = HexaryTrie({})
    for index, item in enumerate(items):
        trie[rlp.encode(index)] = item
    return trie


def execution_block(number, timestamp, parent, logs):
    """Use ethproof's two-receipt layout and preserve every Forge log index."""
    bloom = _bloom(logs)
    encoded = [[log.emitter, list(log.topics), log.data] for log in logs]
    receipts = [
        b"\x02" + rlp.encode([1, 21000, bytes(256), []]),
        b"\x02" + rlp.encode([1, 160000, bloom, encoded]),
    ]
    trie = ordered_trie(receipts)
    # Placeholder type-2 envelopes, never signed or submitted. The validator
    # needs transaction encodings to associate each receipt with a hash.
    transactions = [
        b"\x02" + rlp.encode([
            31337, 2 * number + i, 1, 2_000_000_000, 200000, bytes(20),
            0, b"", [], 0, 1, 1,
        ]) for i in range(2)
    ]
    tx_root = ordered_trie(transactions).root_hash
    # Local Osaka layout. State and consensus fields are placeholders.
    header = rlp.encode([
        parent, keccak(rlp.encode([])), bytes(20), ZERO, tx_root, trie.root_hash,
        bloom, 0, number, 30_000_000, 160000, timestamp, b"", ZERO, bytes(8),
        1_000_000_000, keccak(rlp.encode(b"")), 0, 0, ZERO, sha256(b"").digest(),
    ])
    head = dict(
        number=number, timestamp=timestamp, hash=hx(keccak(header)), stateRoot=hx(ZERO),
        receiptsRoot=hx(trie.root_hash), transactionsRoot=hx(tx_root), rlp=hx(header),
        transactions=list(map(hx, transactions)), receipts=list(map(hx, receipts)),
    )
    nodes = [hx(rlp.encode(n)) for n in trie.get_proof(rlp.encode(1))]
    return head, nodes


def checked_logs(head, nodes, logs):
    for index, expected in enumerate(logs):
        actual = receipt_log(bytes.fromhex(head["receiptsRoot"][2:]), 1, index, nodes)
        require(actual == expected, "receipt log differs from Forge output")
        yield dict(address=hx(actual.emitter), topics=list(map(hx, actual.topics)),
                   data=hx(actual.data), blockNumber=head["number"], logIndex=index)


def profile(test, schedule, line):
    require(test["status"] == "Success", "Forge test failed")
    logs = parse_logs(test)
    require(sum(size for _, _, size in schedule) == len(logs), "wrong log count")
    parent = keccak(f"h{schedule[0][0] - 1}".encode("ascii"))
    listed = {hx(bytes([1]) * 20), hx(bytes([line]) * 20)}
    heads, events, blocks = [], [], []
    for number, timestamp, count in schedule:
        block, logs = logs[:count], logs[count:]
        head, nodes = execution_block(number, timestamp, parent, block)
        parent = bytes.fromhex(head["hash"][2:])
        heads.append(head)
        blocks.append(block)
        events.extend(row for row in checked_logs(head, nodes, block) if row["address"] in listed)
    check_beacon_fixture(heads, blocks)
    return dict(headers=heads, logs=events)


def check_beacon_fixture(heads, blocks):
    # This independent synthetic chain starts at 101 and uses its own clock.
    # It carries the same receipts roots, not the execution headers above.
    witnesses = make_chain(blocks)
    # The first proof opens the entire ancestry, including escrow block 101
    # where there is no log to open individually.
    first = witnesses[0][0]
    history = first["ancestors"][::-1] + [first["updates"][-1]["finalized_header"]]
    for head, target in zip(heads, history, strict=True):
        require(target["execution"]["receipts_root"] == head["receiptsRoot"],
                "beacon fixture receipt root differs")
    for i, proofs in enumerate(witnesses):
        for j, proof in enumerate(proofs):
            log = verify(proof, TEST_ANCHOR, TEST_SLOT)
            require((log.block_number, log.receipt_index, log.log_index) == (101 + i, 1, j),
                    "unexpected synthetic beacon log position")
            expected = blocks[i][j]
            require((log.emitter, log.topics, log.data) == (expected.emitter, expected.topics, expected.data),
                    "beacon fixture changed the log")


def verify_capture(suites):
    gateway = suites[TEST + ":ReturnEventsTest"]["test_results"]["testReturnLogs()"]
    escrow = suites[TEST + ":EscrowReturnEventsTest"]["test_results"]["testEscrowReturnLogs()"]
    traces = {"gateway": profile(gateway, GATEWAY, 3), "escrow": profile(escrow, ESCROW, 4)}
    for name, trace in traces.items():
        require(trace["headers"][-1]["hash"] == TIPS[name], f"{name} synthetic tip differs")
    return traces


if __name__ == "__main__":
    results = json.loads(subprocess.check_output(
        ["forge", "test", "--offline", "-j", "2", "--json", "--match-path", TEST, "-vv"],
        cwd=ROOT, stdin=subprocess.DEVNULL,
    ))
    for name, trace in verify_capture(results).items():
        path = CAPTURES / ("logs.json" if name == "gateway" else "escrow.json")
        require(trace["logs"] == json.loads(path.read_bytes()), "validator capture differs")
        print(name, len(trace["logs"]), "listed logs match")
        for item in trace["headers"]:
            print(item["number"], item["receiptsRoot"])
