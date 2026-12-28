"""Task-owned, no-key, zero-fee loopback node for the signature benchmark."""

import json
import os
import socket
import subprocess
from contextlib import contextmanager
from http.client import HTTPConnection
from time import monotonic, perf_counter_ns, sleep

from eth_abi import decode, encode
from eth_hash.auto import keccak

from .fixture import WIDTH, check

GAS = 16_000_000
CAP = 128_000
SENDERS = ("0x" + "00" * 18 + "1111", "0x" + "00" * 18 + "2222")
INIT = "8f05c61bdba488aaf6f4ba20e9956463425bf0d4bd4f3947b3fcde1daea00089"
RUNTIME = "d3ac6a26159bcd73f8cca31bc226f7d03d16c3ade23630c7f7f2073e1a85a560"
# RawSignatures creation code plus its ABI-encoded leanXMSS constructor argument.
GATE_INIT = "57b55db353a25c23484f252a8a4cbdd03f2ce358fef3813955d1799c04167360"


def hx(value):
    return "0x" + value.hex()


def selector(proto):
    return keccak(proto.encode())[:4]


def elapsed(start):
    return (perf_counter_ns() - start) / 1e6


def calldata(n, slot, offset, rows):
    return selector("verify(uint32,uint64,uint32,bytes)") + encode(
        ["uint32", "uint64", "uint32", "bytes"], [n, slot, offset, rows]
    )


def tx(to, data, sender):
    check(len(data) <= CAP and sender in SENDERS, "test call bounds")
    item = {
        "from": sender,
        "gas": hex(GAS),
        "gasPrice": "0x0",
        "value": "0x0",
        "data": hx(data),
    }
    if to is not None:
        item["to"] = to
    return item


class Node:
    def __init__(self, port, process):
        self.http = HTTPConnection("127.0.0.1", port, timeout=30)
        self.process = process
        self.serial = 0
        self.ready = False

    def rpc(self, method, args=(), error=None):
        check(self.process.poll() is None, "private Anvil exited")
        self.serial += 1
        msg = {"jsonrpc": "2.0", "method": method, "params": args, "id": self.serial}
        self.http.request(
            "POST",
            "/",
            body=json.dumps(msg),
            headers={"Content-Type": "application/json"},
        )
        response = self.http.getresponse()
        reply = json.loads(response.read())
        check(
            response.status == 200 and reply["id"] == self.serial,
            "unexpected RPC envelope",
        )
        if error is not None:
            got = reply.get("error", {}).get("data")
            check(got == error, f"expected {error}, received {got!r}")
            return None
        if "error" in reply:
            raise ValueError(f"local {method} {str(reply['error'])[:180]}")
        return reply["result"]

    def call(self, request, error=None):
        result = self.rpc("eth_call", [request, "latest"], error=error)
        if error is None:
            return bytes.fromhex(result[2:])

    def mine(self, request):
        check(self.ready, "private node not verified")
        digest = self.rpc("eth_sendTransaction", [request])
        limit = monotonic() + 10
        while monotonic() < limit:
            receipt = self.rpc("eth_getTransactionReceipt", [digest])
            if receipt:
                break
            sleep(0.01)
        else:
            raise TimeoutError("local receipt")
        check(
            receipt["transactionHash"] == digest
            and receipt["from"].lower() == request["from"]
            and receipt["to"] == request.get("to")
            and int(receipt["status"], 16) == 1,
            "local receipt mismatch",
        )
        check(
            int(receipt["effectiveGasPrice"], 16) == 0 and not receipt["logs"],
            "expected zero fee and no events",
        )
        gas = int(receipt["gasUsed"], 16)
        check(0 < gas <= GAS, "transaction gas bound")
        return {
            "tx": digest,
            "block": int(receipt["blockNumber"], 16),
            "gas": gas,
            "address": receipt.get("contractAddress"),
            "sender": receipt["from"],
        }

    def verify(self):
        self.ready = False
        client = self.rpc("web3_clientVersion")
        check(
            "anvil" in client.lower() and int(self.rpc("eth_chainId"), 16) == 31337,
            "different local network",
        )
        head = self.rpc("eth_getBlockByNumber", ["latest", False])
        check(
            int(head["number"], 16) == 0
            and int(head["gasLimit"], 16) == GAS
            and int(head["baseFeePerGas"], 16) == 0,
            "unexpected local block configuration",
        )
        check(not self.rpc("eth_accounts"), "unexpected funded test accounts")
        for account in SENDERS:
            check(
                int(self.rpc("eth_getBalance", [account, "latest"]), 16) == 0,
                "nonzero balance",
            )
        self.ready = True
        return client


@contextmanager
def node(scratch):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cmd = [
        "anvil",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--chain-id",
        "31337",
        "--hardfork",
        "prague",
        "--accounts",
        "0",
        "--auto-impersonate",
        "--gas-limit",
        str(GAS),
        "--gas-price",
        "0",
        "--base-fee",
        "0",
        "--silent",
        "--threads",
        "2",
    ]
    process = subprocess.Popen(
        cmd,
        cwd=scratch,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=dict(os.environ, RAYON_NUM_THREADS="2"),
    )
    local = Node(port, process)
    try:
        end = monotonic() + 10
        while monotonic() < end:
            try:
                local.client = local.verify()
                break
            except (ConnectionRefusedError, ConnectionResetError):
                local.http.close()
                sleep(0.05)
        else:
            raise TimeoutError("private Anvil startup")
        yield local
    finally:
        local.http.close()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def deployment_input(artifact, init):
    creation = init.read_bytes()
    check(keccak(creation).hex() == INIT, "different leanXMSS init")
    code = json.loads(artifact.read_bytes())["bytecode"]["object"]
    data = bytes.fromhex(code.removeprefix("0x")) + encode(["bytes"], [creation])
    check(keccak(data).hex() == GATE_INIT, "different benchmark init")
    return data


def deploy(local, artifact, init):
    data = deployment_input(artifact, init)
    start = perf_counter_ns()
    receipt = local.mine(tx(None, data, SENDERS[0]))
    deploy_ms = elapsed(start)
    gate = receipt["address"]

    def read_address(address, name):
        reply = local.call(tx(address, selector(name + "()"), SENDERS[1]))
        return decode(["address"], reply)[0]

    native = read_address(gate, "native")
    xmss = read_address(native, "verifier")
    addresses = {"gate": gate, "native": native, "xmss": xmss}
    runtime = {}
    for key, address in addresses.items():
        body = bytes.fromhex(local.rpc("eth_getCode", [address, "latest"])[2:])
        check(0 < len(body) <= 24576, "runtime size")
        runtime[key] = {"bytes": len(body), "hash": hx(keccak(body))}
    check(runtime["xmss"]["hash"] == "0x" + RUNTIME, "wrong deployed verifier")
    return gate, dict(
        receipt,
        deployMs=deploy_ms,
        bytes=len(data),
        initCodeHash=hx(keccak(data)),
        runtime=runtime,
    )


def execute(local, gate, n, slot, offset, rows, seat):
    t = perf_counter_ns()
    data = calldata(n, slot, offset, rows)
    expect = keccak(rows)
    zeros = data.count(0)
    tokens = zeros + (len(data) - zeros) * 4
    encode_ms = elapsed(t)
    t = perf_counter_ns()
    preview = local.call(tx(gate, data, SENDERS[1 - seat]))
    eth_call_ms = elapsed(t)
    count, observed, body_gas = decode(["uint256", "bytes32", "uint256"], preview)
    check(count == len(rows) // WIDTH and observed == expect, "simulation output")
    t = perf_counter_ns()
    receipt = local.mine(tx(gate, data, SENDERS[seat]))
    receipt_ms = elapsed(t)
    t = perf_counter_ns()
    mined = local.rpc("eth_getTransactionByHash", [receipt["tx"]])
    check(
        mined["input"] == hx(data)
        and mined["to"] == gate
        and mined["from"] == SENDERS[seat]
        and int(mined["value"], 16) == 0,
        "different mined input",
    )
    audit_ms = elapsed(t)
    floor = 21000 + 10 * tokens
    check(receipt["gas"] >= floor, "Prague floor")
    return dict(
        receipt,
        rows=count,
        calldataKeccak=hx(keccak(data)),
        rowsKeccak=hx(expect),
        slot=slot,
        offset=offset,
        bytes=len(data),
        nonzero=len(data) - zeros,
        executionGas=body_gas,
        intrinsic=21000 + 4 * tokens,
        floor=floor,
        encodeMs=encode_ms,
        ethCallMs=eth_call_ms,
        receiptMs=receipt_ms,
        inputAuditMs=audit_ms,
    )
