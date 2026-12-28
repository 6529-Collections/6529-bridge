"""Replay only the checked synthetic daily fixtures on a fresh local Anvil.

No RPC option, external signing, real keys or fork. A transaction receipt
includes intrinsic gas and the calldata floor. Wallet readings are eth_call.
"""

import argparse
from contextlib import contextmanager
import http.client
import json
import socket
import subprocess
import time

from eth_abi import decode

from reader.codec import check
from . import daily_sync as sync, daily_wallet as wallet, native_daily as native
from .certified_standing import FEED, APP, DEPLOYER
from .sepolia import ROOT, calldata, raw

ALL = 63
SIZE = 2264


def smallest_quorum(weights):
    """Favor the heaviest eligible seats. Resolve ties in canonical seat order."""
    check(len(weights) == 6 and all(type(w) is int and w > 0 for w in weights), "wrong weights")
    mask = weight = 0
    for i in sorted(range(6), key=lambda j: -weights[j]):
        mask |= 1 << i
        weight += weights[i]
        if weight * 3 > sum(weights) * 2:
            return mask
    raise ValueError("no quorum")


def subset(shares, mask):
    check(type(mask) is int and 0 < mask <= ALL and len(shares) == 6 * SIZE, "wrong set")
    return b"".join(shares[i * SIZE:(i + 1) * SIZE] for i in range(6) if mask >> i & 1)


def hx(value):
    return "0x" + value.hex()


def artifact(name):
    path = ROOT / "work/foundry-out" / (name + ".sol") / (name + ".json")
    return json.loads(path.read_bytes())


def send(rpc, label, data, create=None, *, seat=0):
    """Use only the fresh development chain's own test accounts."""
    check(rpc("eth_chainId") == hex(31337) and create in (None, FEED, APP), "wrong destination")
    check(seat in (0, 1) and (seat == 0 or create is None), "bad local sender")
    sender = rpc("eth_accounts")[seat]
    tx = {"data": data, "from": sender, "gas": hex(16000000)}
    if create is None:
        tx["to"] = hx(FEED)
    rpc("eth_call", tx, "latest")
    tid = rpc("eth_sendTransaction", tx)
    for _ in range(50):
        receipt = rpc("eth_getTransactionReceipt", tid)
        if receipt:
            break
        time.sleep(0.1)
    check(receipt and receipt["transactionHash"] == tid and receipt["status"] == "0x1" and
          receipt["from"] == sender and receipt["contractAddress"] == (hx(create) if create else None),
          "local transaction failed")
    block = rpc("eth_getBlockByNumber", receipt["blockNumber"], False)
    check(block["hash"] == receipt["blockHash"] and tid in block["transactions"], "wrong local block")
    return dict(action=label, gas=int(receipt["gasUsed"], 16), size=len(raw(data)), sender=seat)


def chain(*, timestamp=None):
    return _anvil(31337, timestamp=timestamp)


def simulated_sepolia():
    """Use the testnet chain ID inside a new local process with no fork."""
    return _anvil(11155111)


@contextmanager
def _anvil(chain_id, *, timestamp=None):
    check(chain_id in (31337, 11155111), "wrong local simulation")
    if timestamp is not None:
        check(type(timestamp) is int and 0 < timestamp < 1 << 64, "invalid local genesis timestamp")
    extra = [] if timestamp is None else ["--timestamp", str(timestamp)]
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    with subprocess.Popen(["anvil", "--silent", "--host", "127.0.0.1", "--port", str(port),
                           "--hardfork", "prague", "--chain-id", str(chain_id), "--gas-limit", "30000000", *extra],
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
        # Keep one local connection for the whole replay. A long history can
        # exhaust ephemeral ports if each sequential read opens a new one.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)

        def rpc(method, *args, expected_error=None):
            check(child.poll() is None, "local anvil stopped")
            try:
                body = json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=args))
                conn.request("POST", "/", body, {"Content-Type": "application/json"})
                response = json.loads(conn.getresponse().read())
                if expected_error is not None:
                    check(method == "eth_call" and response.get("id") == 1 and
                          response.get("error", {}).get("data") == expected_error, "unexpected local response")
                    return True
                check(response.get("id") == 1 and "result" in response, "failed local " + method)
                return response["result"]
            except (OSError, http.client.HTTPException):
                conn.close()
                raise

        try:
            for _ in range(60):
                try:
                    check(rpc("eth_chainId") == hex(chain_id), "other chain")
                    break
                except OSError:
                    time.sleep(0.1)
            check(rpc("web3_clientVersion").lower().startswith("anvil") and
                  rpc("eth_accounts")[0] == hx(DEPLOYER) and rpc("eth_blockNumber") == "0x0" and
                  rpc("eth_getTransactionCount", hx(DEPLOYER), "latest") == "0x0", "expected fresh local chain")
            yield rpc
        finally:
            conn.close()
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=10)


def replay(kind, anchor):
    check(kind in ("fixed", "quorum", "native"), "unknown history")
    live = kind == "native"
    feed, app = artifact("NativeDaily" if live else "DailySynchronized"), artifact("DailyWallet")
    creation = (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes()
    if live:
        start, steps = decode(native.TYPES, native.FIXTURE.read_bytes())
        args = anchor, start, creation
    else:
        network, seats, first, second, days, shares, renewal = decode(sync.TYPES, sync.FIXTURE.read_bytes())
        subject, headers, proofs = decode(wallet.TYPES, wallet.FIXTURE.read_bytes())
        args = anchor, network, seats, first, list(map(sync.day_hash, days)), creation
        steps = zip(days, headers, shares, [subject] * 6, proofs, strict=True)
    bills = []
    with chain() as rpc:
        bills.append(send(rpc, "feed", calldata(feed, "constructor", *args), FEED))
        bills.append(send(rpc, "reader", calldata(app, "constructor", hx(FEED)), APP))
        for i, (day, header, vote, address, proof) in enumerate(steps):
            if live:
                mask = ALL
                body = calldata(feed, "submit", day, header, vote)
            else:
                if i == 3:
                    bills.append(send(rpc, "renew", calldata(feed, "renew", second, renewal)))
                mask = smallest_quorum(day[-1]) if kind == "quorum" else ALL
                body = calldata(feed, "submit", day, mask, subset(vote, mask))
            bills.append(send(rpc, "accept", body))
            request = calldata(app, "atLatest", day, header, address, proof)
            read = rpc("eth_call", {"to": hx(APP), "data": request}, "latest")
            result, = decode(["(bytes32,uint64,uint64,uint8)"], raw(read))
            check(result == proof[0], "different standing")
            bills[-1].update(day=day[0], mask=mask, count=mask.bit_count(), walletTDH=result[2])
    return dict(kind=kind, receipts=bills, total_gas=sum(b["gas"] for b in bills),
                update_gas=sum(b["gas"] for b in bills[2:]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history", choices=("fixed", "quorum", "native"))
    parser.add_argument("anchor", help="independently recorded 32-byte pin")
    options = parser.parse_args()
    print(json.dumps(replay(options.history, raw(options.anchor)), indent=2))
