"""Replay the signed synthetic SHS delivery packets on a private, disposable Anvil."""
import argparse
import http.client
import json
import socket
import subprocess
import time
from contextlib import contextmanager

from eth_abi import encode
from eth_hash.auto import keccak

from .compile_lab import HERE, MODULES, build, check, verified


def selector(name):
    return keccak(name.encode())[:4]


@contextmanager
def local(*, timestamp=1800000000, accounts=3):
    check(type(accounts) is int and accounts in (3, 76), "local account set")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    args = ["anvil", "--host", "127.0.0.1", "--port", str(port), "--chain-id", "31337",
            "--hardfork", "prague", "--timestamp", str(timestamp), "--accounts", str(accounts),
            "--silent", "--gas-limit", "30000000", "-j", "2"]
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as child:
        # Reuse a single loopback socket for this chain's many trace calls.
        # Only the readiness probes below may be retried.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)

        def rpc(method, *params):
            check(child.poll() is None, "local Anvil exited")
            try:
                body = dict(jsonrpc="2.0", id=1, method=method, params=params)
                conn.request("POST", "/", json.dumps(body), {"Content-Type": "application/json"})
                result = json.loads(conn.getresponse().read())
                check("result" in result, result.get("error"))
                return result["result"]
            except OSError:
                conn.close()
                raise
        try:
            for _ in range(100):
                try:
                    check(rpc("eth_chainId") == "0x7a69" and rpc("eth_blockNumber") == "0x0", "fresh lab")
                    break
                except OSError:
                    time.sleep(0.05)
            else:
                raise RuntimeError("Anvil failed to start")
            rpc.loopback_port = port  # Let an isolated observer reconnect to this disposable chain.
            yield rpc
        finally:
            conn.close()
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=10)


def pages(profile, spec):
    raw = verified(HERE / "fixtures" / (profile + ".bin"), spec["pageHash"])
    check(len(raw) == 32 << spec["depth"], "page size")
    levels = [[raw[i:i+32] for i in range(0, len(raw), 32)]]
    while len(levels[-1]) > 1:
        prev = levels[-1]
        levels.append([keccak(a+b) for a, b in zip(prev[::2], prev[1::2], strict=True)])
    for i in range(len(raw) // 16384):
        branch = [level[(i >> j) ^ 1] for j, level in enumerate(levels[9:-1])]
        yield selector("install(uint256,bytes,bytes32[])") + encode(
            ["uint256", "bytes", "bytes32[]"], [i, raw[i*16384:(i+1)*16384], branch])


def install(profile, spec, code, send):
    """Deploy in the pinned nonce order, then install every authenticated page."""
    addresses = {}
    setup = 0
    for name in (*MODULES, "Initial", "RosterLite", "Trial", "Burst"):
        init = code[name]
        if name == "Burst":
            init += encode(["address"]*3, [addresses[n] for n in ("RosterLite", "Trial", MODULES[-1])])
        addresses[name], cost = send(init, int(name == "Initial"))
        setup += cost
    for i, page in enumerate(pages(profile, spec)):
        _, gas = send(page, (i+1) % 3, addresses[MODULES[-1]])
        setup += gas
    return addresses, setup


def replay(rpc, profile, spec, code, route):
    users = rpc("eth_accounts")
    check(len(users) == 3, "unexpected sender count")
    test = spec["tests"][route]

    def send(data, sender, to=None, ok=True):
        check(len(data) <= 125000, "lab input cap")
        req = {"from": users[sender], "gas": hex(16_000_000), "data": "0x"+data.hex()}
        if to:
            req["to"] = to
        tx = rpc("eth_sendTransaction", req)
        deadline = time.monotonic() + 15
        while (rc := rpc("eth_getTransactionReceipt", tx)) is None:
            check(time.monotonic() < deadline, ("receipt unavailable", route, tx))
            time.sleep(0.02)
        check(rc["transactionHash"] == tx and int(rc["status"], 16) == ok,
              (route, tx, "expected", ok, "received", rc["status"]))
        check(ok or not rc["logs"], "events on failure")
        return rc["contractAddress"], int(rc["gasUsed"], 16)

    addresses, setup = install(profile, spec, code, send)
    check(setup == test["setup"], ("installation gas", setup, test["setup"]))
    gate = addresses["Burst"]

    def read(fn):
        return rpc("eth_call", {"to": gate, "data": "0x"+selector(fn+"()").hex()}, "latest")

    for index, step in enumerate(test["steps"]):
        before = read("accepted")
        a, b = [verified(HERE / "fixtures" / (h+".abi"), h) for h in step["inputs"]]
        send(b, 0, gate, False)
        _, first = send(a, 1, gate)
        send(a, 2, gate, False)
        check(read("accepted") == before, "preparation must not publish")
        check(int(read("depth"), 16) == index, "premature advance")
        if step["height"] == 304:
            # A syntactically complete packet with an altered proof cannot finalize.
            changed = bytearray(b)
            changed[len(changed)//2] ^= 1
            send(changed, 0, gate, False)
            check(read("accepted") == before, "modified proof published")
        _, second = send(b, 2, gate)
        check(first+second == step["gas"], ("delivery gas", first+second, step["gas"]))
        accepted = read("accepted")
        check(accepted != before and int(read("depth"), 16) == index+1, "no advancement")
        check(read("latest")[66:130] == step["root"][2:], "different block")
        send(b, 1, gate, False)
        check(read("accepted") == accepted, "duplicate changed state")
        print(profile, route, step["height"], first+second, flush=True)
    check(read("latest") == test["latest"], "different final state")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("choice", "cached"))
    parser.add_argument("--original", action="store_true", help="reproduce the original published measurements")
    args = parser.parse_args()
    profile = args.profile
    spec, contracts = build(profile, current=not args.original)
    if not args.original:
        from .routing import verify
        verify(profile, spec, contracts)
    for name in spec["tests"]:
        with local() as rpc:
            replay(rpc, profile, spec, contracts, name)
