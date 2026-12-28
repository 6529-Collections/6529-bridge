"""Create the two synthetic Ethereum instructions for the validator replay."""
import json
import sys
from pathlib import Path
from eth_hash.auto import keccak
from eth_abi import encode


def create(runtime):
    recipient = b"\x42" * 20
    token = b"\x33" * 20
    domain = keccak(encode(["bytes32", "bytes32", "uint256", "address"], [
        keccak(b"6529.EthereumExecution.v2"), b"\x07"*32, 31337, b"\x09"*20]))
    transfer = bytes.fromhex("a9059cbb") + encode(["address", "uint256"], [recipient, 73])
    def call(to, code, value, data, result):
        return "0x" + encode(["address","bytes32","uint256","uint64","bytes","bytes32"],
                             [to,code,value,150000,data,keccak(result)]).hex()
    return {"domain": "0x"+domain.hex(), "payloads": [
        call(recipient, bytes(32), 10**17, b"", b""),
        call(token, keccak(runtime), 0, transfer, encode(["bool"], [True])),
    ]}


if __name__ == "__main__":
    runtime = json.loads(Path(sys.argv[1]).read_text())["deployedBytecode"]["object"]
    print(json.dumps(create(bytes.fromhex(runtime[2:])), indent=2))
