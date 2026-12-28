"""Local RPC and binary fixtures for checkpoint verification and delivery."""
from time import monotonic, sleep

from eth_abi import encode
from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE, check, verified
from research.indexed.replay import selector

ARGS = ["bytes", "(bytes32,bytes32,bytes32,bytes32)", "bytes", "bytes", "bytes32", "bytes", "bytes"]


def call(signature, *args):
    fields = signature.split("(")[1][:-1]
    return selector(signature) + (encode(fields.split(","), args) if fields else b"")


def fixtures(step):
    return [verified(HERE / "fixtures" / (h + ".abi"), h) for h in step["inputs"]]


class Trial:
    def __init__(self, rpc):
        self.rpc = rpc
        self.users = rpc("eth_accounts")
        check(len(self.users) == 3, "local roles")
        self.rejected = 0

    def read(self, address, signature, *args):
        data = call(signature, *args)
        raw = self.rpc("eth_call", {"to": address, "data": "0x" + data.hex()}, "latest")
        return bytes.fromhex(raw[2:])

    def balance(self, address):
        return int(self.rpc("eth_getBalance", address, "latest"), 16)

    def send(self, data, sender, to=None, *, value=0, reject=None):
        check(len(data) <= 125_000, "lab input cap")
        tx = {"from": self.users[sender], "gas": hex(16_000_000), "value": hex(value),
              "data": "0x" + data.hex()}
        if to:
            tx["to"] = to
        txid = self.rpc("eth_sendTransaction", tx)
        deadline = monotonic() + 15
        while (receipt := self.rpc("eth_getTransactionReceipt", txid)) is None:
            check(monotonic() < deadline, ("receipt timeout", txid))
            sleep(0.02)
        check(receipt["transactionHash"] == txid and int(receipt["status"], 16) == int(not reject),
              ("receipt", txid, sender, data[:4].hex(), reject))
        gas = int(receipt["gasUsed"], 16)
        if reject:
            check(not receipt["logs"] and gas < 16_000_000, "failed call emitted logs or used all gas")
            # Repeat at the exact receipt block to check why the call reverted.
            try:
                self.rpc("eth_call", tx, receipt["blockNumber"])
            except ValueError as exc:
                error = exc.args[0]
                check(isinstance(error, dict) and error.get("data") == "0x" + reject.hex(),
                      ("unexpected revert", reject.hex(), error))
            else:
                raise ValueError("reverted transaction unexpectedly succeeded in simulation")
            self.rejected += 1
        self.receipt = receipt
        return receipt["contractAddress"], gas
