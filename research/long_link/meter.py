"""Local-only Prague receipts and controls. No endpoint or account arguments."""

import json
from contextlib import contextmanager
from hashlib import sha256
from time import sleep

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19 import compact
from tools.r19 import recovery_cost as rc
from tools.r19.compact import hx
from tools.r19.compact_cost import (
    APP,
    FEED,
    SEE,
    Local,
    calldata,
    send_update,
    tx_record,
)
from tools.r19.daily_cost import chain
from tools.r19.sepolia import raw

from .archive import HELPER, NATIVE, PRE
from .build import PIN

ZERO = bytes(32)
CEILING = 1 << 24
RUNTIME = {
    "loop": "0x0e7473b764b5b7647229bc449d98bf8a10f0d7e0976c348b76692f5ecc87f4c8",
    "marker": "0xfc3e1de7e69d242c420e50ee7f7376e928d5743185711bb9c7a08979fda507ea",
}


def fingerprint(document):
    return sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


@contextmanager
def local():
    with chain(timestamp=1830000000) as rpc:
        rpc("anvil_setBlockTimestampInterval", 1)
        yield rpc


def attest(rpc, rows):
    for row in rows:
        receipt = rpc("eth_getTransactionReceipt", row["tx"])
        check(
            receipt["transactionHash"] == row["tx"]
            and receipt["blockHash"] == row["block"]
            and int(receipt["gasUsed"], 16) == row["gas"],
            "receipt no longer matches",
        )
        row["receiptSha256"] = fingerprint(receipt)


def higher_limit(v, data, seat, tag, initial):
    """Only diagnose a failure of the ordinary 16M endpoint. Preserve the failed receipt."""
    rpc = v.rpc
    check(rpc("eth_chainId") == hex(31337), "not local")
    accounts = rpc("eth_accounts")
    tx = {"data": data, "to": SEE, "from": accounts[1 - seat]}
    # Require the exact same input to succeed with additional gas.
    preview = raw(rpc("eth_call", dict(tx, gas=hex(CEILING)), "latest"))
    tx["from"] = accounts[seat]

    def mine(limit, success):
        tid = rpc("eth_sendTransaction", dict(tx, gas=hex(limit)))
        for _ in range(100):
            receipt = rpc("eth_getTransactionReceipt", tid)
            if receipt:
                break
            sleep(0.05)
        check(
            receipt
            and receipt["transactionHash"] == tid
            and receipt["status"] == hex(success)
            and receipt["from"] == tx["from"]
            and receipt["to"] == SEE
            and rpc("eth_getBlockByNumber", receipt["blockNumber"], False)["hash"]
            == receipt["blockHash"],
            "unexpected gas probe",
        )
        return receipt

    failure = mine(rc.RATE, 0)
    check(
        not failure["logs"] and rc.origin(v) == (tag, initial), "failure changed state"
    )
    return preview, mine(CEILING, 1), tx_record(failure, "ceiling-refusal", data)


def deliver(v, data, seat, staging, tag, initial):
    if not staging:
        tx = {
            "data": data,
            "to": SEE,
            "from": v.rpc("eth_accounts")[1 - seat],
            "gas": hex(rc.RATE),
        }
        try:
            v.rpc("eth_call", tx, "latest")
        except ValueError as exc:
            check(str(exc) == "failed local eth_call", "unexpected local response")
            return higher_limit(v, data, seat, tag, initial)
    before, tx = send_update(v.rpc, data, seat)
    return before, tx, None


def mutated(items, i, other):
    return (*items[:i], other, *items[i + 1 :])


def test_bad_deploy(v, b, rpc):
    labels = []
    sender = rpc("eth_accounts")[1]

    def attempt(label, start, initial, helper=FEED, expected=None):
        helper_hash = keccak(raw(rpc("eth_getCode", hx(helper), "latest")))
        other = expected or compact.pin(start, initial, helper_hash)
        data = calldata(v.contract, "constructor", other, start, initial, hx(helper))
        reply = rpc(
            "eth_call",
            dict(data=data, gas=hex(16_000_000), **{"from": sender}),
            "latest",
            expected_error=hx(keccak(b"BadBootstrap()")[:4]),
        )
        check(reply, "failed refusal")
        labels.append(label)

    s = b.start
    initial = b.anchor(0)
    attempt("wrong explicit pin", s, initial, expected=keccak(raw(PIN)))
    attempt(
        "other genesis file root with caller pin", mutated(s, 0, keccak(s[0])), initial
    )
    attempt("other release with caller pin", mutated(s, 3, keccak(s[3])), initial)
    for i in (1, 17):
        suffix = mutated(s[4], i, keccak(s[4][i]))
        attempt(
            f"other rule {i + 1} root with caller pin", mutated(s, 4, suffix), initial
        )
    attempt("other helper runtime with caller pin", s, initial, APP)
    attempt("other initial checkpoint", s, (keccak(ZERO), s[-1]))
    attempt("other activation", mutated(s, 1, keccak(s[1])), initial)
    attempt("other network", mutated(s, 6, mutated(s[6], 0, keccak(s[-1][0]))), initial)
    tag, before = rc.origin(v)
    rpc("anvil_setChainId", 31338)
    check(rpc("eth_chainId") == hex(31338), "alternate local chain")
    attempt("other local chain ID", s, initial)
    rpc("anvil_setChainId", 31337)
    check(rc.origin(v) == (tag, before), "control changed origin")
    return labels


def smoke(dest, b, out):
    with local() as rpc:
        v = Local(b, rpc, 0, out, recovery=True)
        tag, initial = rc.origin(v)
        check(
            v.pin == raw(PIN) and initial[5] == 0 and initial[0] == b.start[-1][0],
            "wrong bootstrap",
        )
        check(
            v.call("authorized", 20746) == b.start[-1][11]
            and v.call("authorized", 20747) == ZERO,
            "roster authority",
        )
        check(
            all(v.call("schedule", i) == root for i, root in enumerate(b.start[4])),
            "wrong schedule",
        )
        check(
            v.call("network") == b.start[-1][0] and v.call("openings")[12:] == FEED,
            "wrong dependencies",
        )
        contracts = {}
        for name, addr in [
            ("helper", FEED),
            ("meter", APP),
            ("evidence", v.call("verifier")[12:]),
        ]:
            code = raw(rpc("eth_getCode", hx(addr), "latest"))
            check(0 < len(code) <= 24576, "wrong deployment size")
            contracts[name] = {
                "address": hx(addr),
                "runtimeBytes": len(code),
                "runtimeHash": hx(keccak(code)),
            }
        check(
            contracts["helper"]["runtimeHash"] == HELPER
            and contracts["meter"]["runtimeHash"] == RUNTIME[dest.name],
            "unexpected deployment",
        )
        rejected = test_bad_deploy(v, b, rpc)
        attest(rpc, v.receipts)
        report = {
            "chain": 31337,
            "anchorSha256": PRE,
            "bootstrap": PIN,
            "native": NATIVE,
            "scope": hx(tag),
            "contracts": contracts,
            "rejected": rejected,
            "receipts": v.receipts,
        }
    (dest / "deployment.json").write_text(json.dumps(report, indent=2))
    print(
        dest.name,
        contracts,
        len(rejected),
        [(i["gas"], i["size"]) for i in v.receipts],
        flush=True,
    )


def refuses(v, method, payload, selector, seat=0):
    tx = {
        "data": calldata(v.contract, method, *payload),
        "from": v.rpc("eth_accounts")[seat],
        "to": SEE,
        "gas": hex(rc.RATE),
    }
    check(
        v.rpc(
            "eth_call", tx, "latest", expected_error=hx(keccak(selector.encode())[:4])
        ),
        "wrong refusal",
    )


def prior_controls(b, v, tag):
    first = b.link(0, 33, set())
    second = b.link(264, 69, {20746, 20747})
    refuses(v, "prepare", (tag, []), "BadSequence()")
    refuses(v, "prepare", (tag, [first, second]), "BadSequence()")
    refuses(v, "prepare", (keccak(tag), [first]), "BadSequence()")
    refuses(v, "prepare", (tag, [second]), "BadSequence()")
    refuses(v, "advance", (tag + b.encode([first, second]),), "BadSequence()")
    refuses(v, "verify", ([first],), "BadSequence()")
    damaged = mutated(first, 2, first[2][:-1] + bytes([first[2][-1] ^ 1]))
    refuses(v, "prepare", (tag, [damaged]), "WrongHistory()")
    wrong_state = mutated(first[0][1], 16, keccak(first[0][1][16]))
    damaged = mutated(first, 0, (first[0][0], wrong_state))
    refuses(v, "prepare", (tag, [damaged]), "BadBlock()")
    damaged = mutated(first, 3, mutated(first[3], 1, first[3][0]))
    refuses(v, "prepare", (tag, [damaged]), "WrongRoster()")
    check(
        rc.progress(v, 20747) == (0, ZERO, ZERO) and v.call("installed", 20746) == ZERO,
        "refusal changed progress",
    )
    return [
        "empty",
        "multiple",
        "wrong scope",
        "gap",
        "multiple advance",
        "direct verify",
        "ancestry",
        "rule root",
        "incorrect old roster",
    ]
