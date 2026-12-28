"""Export checked Ethereum facts for an offline native payout test. No live RPC."""
import argparse
import json
from pathlib import Path

from eth_hash.auto import keccak
import rlp
from trie import HexaryTrie

from .cycle import TOPIC, check, raw, run, word
from .emissions import UNIT


def hx(data):
    return "0x" + data.hex()


def header_rlp(block):
    fields = ("parentHash sha3Uncles miner stateRoot transactionsRoot receiptsRoot logsBloom "
              "difficulty number gasLimit gasUsed timestamp extraData mixHash nonce baseFeePerGas "
              "withdrawalsRoot blobGasUsed excessBlobGas parentBeaconBlockRoot requestsHash").split()
    integers = set("difficulty number gasLimit gasUsed timestamp baseFeePerGas blobGasUsed excessBlobGas".split())
    encoded = rlp.encode([int(block[k], 16) if k in integers else raw(block[k]) for k in fields])
    check(keccak(encoded) == raw(block["hash"]), "Prague header")
    return encoded


def receipt_packet(block, receipt):
    logs = [[raw(e["address"]), list(map(raw, e["topics"])), raw(e["data"])] for e in receipt["logs"]]
    index, = [i for i, (_, topics, _) in enumerate(logs) if topics and topics[0] == TOPIC]
    encoded = b"\x02" + rlp.encode([1, int(receipt["cumulativeGasUsed"], 16), raw(receipt["logsBloom"]), logs])
    trie = HexaryTrie({})
    trie[rlp.encode(0)] = encoded
    check(trie.root_hash == raw(block["receiptsRoot"]), "receipts root")
    address, topics, data = logs[index]
    return dict(transactionIndex=0, transactionHash=receipt["transactionHash"], logIndex=index,
                address=hx(address), topics=list(map(hx, topics)), data=hx(data), receipt=hx(encoded),
                receiptProof=[hx(rlp.encode(n)) for n in trie.get_proof(rlp.encode(0))])


def recorder(cases):

    def record(mode, rpc, endpoint, runtime, gate, step, target, output, committed, deadline, receipt, fact):
        block = rpc("eth_getBlockByNumber", "latest", False)
        slot = keccak(target.statement + word(0))
        proof = rpc("eth_getProof", endpoint, [hx(slot)], block["number"])
        storage, = proof["storageProof"]
        check(int(block["timestamp"], 16) == fact.observed and raw(proof["codeHash"]) == runtime,
              "delivery evidence")
        cases[mode] = dict(
            network=hx(step.state[:32]), chainId=int(rpc("eth_chainId"), 16),
            route=hx(target.route), gate=gate, endpoint=endpoint, runtimeHash=hx(runtime),
            parent=hx(target.parent), height=target.height, statement=hx(target.statement),
            output=hx(output), committedAt=committed, deadline=deadline,
            prover="0x" + "11"*20, proverAmount=str(200*UNIT), courierAmount=str(180*UNIT),
            courier=hx(fact.courier) if receipt else None, deliveredAt=fact.delivered,
            reserveBefore=str(8_975_396 * UNIT // 1000),
            funding="reserve" if mode in ("scheduled", "miss") else "deposits",
            deposits=[] if mode in ("scheduled", "miss") else [
                dict(owner=hx(bytes([n])*20), amount=str(coins*UNIT))
                for n, coins in zip((34, 51, 68), (300, 200, 500))],
            blockHeight=int(block["number"], 16), blockTime=fact.observed, blockHash=block["hash"],
            header=hx(header_rlp(block)), stateRoot=block["stateRoot"], receiptsRoot=block["receiptsRoot"],
            slot=hx(slot), value=hx(word(int(storage["value"], 16))), accountProof=proof["accountProof"],
            storageProof=storage["proof"], event=receipt_packet(block, receipt) if receipt else None,
            expectedPaid=str(380*UNIT if mode in ("scheduled", "accelerated") else 0))

    return record


def collect(*, integrated=False, grid=False):
    check(not grid or integrated, "grid requires integrated endpoint")
    cases = {}
    record = recorder(cases)
    if integrated:
        from .combined import exercise
        result = exercise("cached", capture=record, grid=grid)
    else:
        result = run("cached", capture=record)
    return dict(version=1, profile=result["profile"], cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--integrated", action="store_true")
    parser.add_argument("--grid", action="store_true")
    args = parser.parse_args()
    dest = args.path
    body = json.dumps(collect(integrated=args.integrated, grid=args.grid), sort_keys=True, indent=2)
    with dest.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(body + "\n")
