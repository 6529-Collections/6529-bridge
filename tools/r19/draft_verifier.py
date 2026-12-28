"""Functional checks against the EIP-8483 draft's single-signature bytecode.

The original feed still requires its original code hash. No registration,
chain activation, predeploy or RPC endpoint option is part of this test.
"""

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from .certified_standing import FEED
from .daily_cost import hx, send
from .sepolia import ROOT, raw

INIT = bytes.fromhex("3c73f9b475ac5c3639d060a305a533e7978002fc80e67251a7ee0b69fb4b695f")
RUNTIME = bytes.fromhex("34334d08c800f1af261fec61ad580792487f1113de46147bb9c4587a167972ac")
SELECTOR = bytes.fromhex("de8f50a1")


class DraftVerifier:
    def __init__(self, rpc):
        self.rpc = rpc
        self.accepted = 0
        code = (ROOT / "fixtures/r19/lean-xmss/eip8483.bin").read_bytes()
        check(len(code) == 926 and keccak(code) == INIT, "wrong draft init code")
        send(rpc, "draft", hx(code), FEED)
        result = raw(rpc("eth_getCode", hx(FEED), "latest"))
        check(len(result) == 908 and keccak(result) == RUNTIME, "wrong draft runtime")

    def verify(self, key, message, signature):
        check((len(key), len(message), len(signature)) == (40, 40, 2264), "wrong test profile")
        payload = SELECTOR + encode(["bytes"] * 3, [key, message, signature])
        check(len(payload) == 2596, "wrong ABI encoding")
        response = raw(self.rpc("eth_call", {"to": hx(FEED), "data": hx(payload)}, "latest"))
        check(response in (bytes(32), bytes(31) + b"\x01"), "unexpected verifier result")
        self.accepted += response[-1]
        return bool(response[-1])
