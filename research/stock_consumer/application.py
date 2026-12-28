"""Read StateFacts at publication and measure calls on disposable child branches."""

from eth_hash.auto import keccak

from reader.codec import check
from research.stock_recovery.audit import retained
from research.stock_warm.window import LAGS, clocks
from tools.r19.annual_cost_local import THIRD, bill
from tools.r19.compact import hx
from tools.r19.compact_cost import send_update, tx_receipt, tx_record
from tools.r19.delayed_cost import fields
from tools.r19.sepolia import raw

from .policy import evaluate
from .witness import WALLET, calls, fingerprint, load

GENESIS = bytes.fromhex(
    "74aafc83cca9ee2dd7c3749f16f28470cc041f104f3d7ce0834c21099ada2570"
)


def policy(observation, published):
    epoch = observation["epoch"]
    native = observation["nativeMs"]
    pages = clocks(epoch, epoch * 8 + 24, native)
    lag = published - native // 1000 - 720
    check(lag in LAGS, "unexpected publication delay")
    return evaluate(observation, published, pages[LAGS.index(lag)])


def measure(rpc, case):
    data, value, failure = case
    cost = bill(rpc, hx(data), THIRD, seat=2, expected=value, refused=failure)
    receipt = tx_receipt(rpc)
    tx = rpc("eth_getTransactionByHash", receipt["transactionHash"])
    check(
        raw(tx["input"]) == data
        and int(tx["value"], 16) == 0
        and not receipt["logs"]
        and int(receipt["gasUsed"], 16) == cost["gas"]
        and receipt["from"] == rpc("eth_accounts")[2]
        and receipt["to"] == hx(THIRD),
        "different local read",
    )
    return {
        **cost,
        "tx": tx["hash"],
        "status": int(receipt["status"], 16),
        "number": int(receipt["blockNumber"], 16),
        "block": receipt["blockHash"],
        "expected": hx(value if failure is None else keccak(failure.encode())[:4]),
    }


def live(folder, observer, accepted):
    rpc = observer.rpc
    bundle = load(folder, accepted)
    snapshot, info, binding = bundle[:3]
    view = observer.view(snapshot, folder, WALLET, accepted[1])
    block = rpc("eth_getBlockByNumber", "latest", False)
    tag = block["number"]
    queries = calls(bundle, GENESIS)
    check(
        observer.address == THIRD
        and block["hash"] == view["destinationHash"]
        and view["calldataSha256"] == fingerprint(queries["tdh"][0])
        and all(view[k] == v for k, v in info.items()),
        "different wallet result",
    )
    for data, value, reason in queries.values():
        tx = {"to": hx(THIRD), "from": hx(WALLET), "data": hx(data)}
        if reason is None:
            check(raw(rpc("eth_call", tx, tag)) == value, "read mismatch")
        else:
            rpc("eth_call", tx, tag, expected_error=hx(keccak(reason.encode())[:4]))
    check(
        rpc("eth_getBlockByNumber", "latest", False)["hash"] == block["hash"],
        "different read head",
    )
    return {
        "wallet": view,
        "binding": binding,
        "policy": policy(info, int(block["timestamp"], 16)),
    }


def meter(folder, feed, trial, work):
    """Repeat the exact update from the common prepared parent on a fresh branch."""
    target = trial["transactions"][0]
    data = retained(work / f"{trial['support']}-{trial['delay']}", target)
    feed.rpc("evm_setNextBlockTimestamp", trial["included"])
    _, receipt = send_update(feed.rpc, hx(data), target["seat"])
    pub = tx_record(receipt, "advance", hx(data))
    check(
        all(
            pub[k] == target[k]
            for k in (
                "action",
                "gas",
                "calldata",
                "number",
                "size",
                "sender",
                "nonzero",
            )
        ),
        "different metered publication",
    )
    accepted = feed.latest()
    check(
        hx(accepted[1]) == trial["root"]
        and hx(accepted[2]) == trial["state"]
        and accepted[3] == trial["epoch"]
        and int(feed.rpc("eth_getBlockByNumber", "latest", False)["timestamp"], 16)
        == trial["included"],
        "different metered state",
    )
    queries = calls(load(folder, accepted), GENESIS)
    observed = trial["observed"]
    observed["replayed"] = pub
    observed["calls"] = {k: measure(feed.rpc, case) for k, case in queries.items()}
    check(
        feed.latest() == accepted, "application read changed the published checkpoint"
    )


def verify(folder, result, tx, row):
    bundle = load(folder, fields(row))
    _, info, binding = bundle[:3]
    view = result["wallet"]
    check(
        all(
            result["replayed"][k] == tx[k]
            for k in (
                "action",
                "gas",
                "calldata",
                "number",
                "size",
                "sender",
                "nonzero",
            )
        ),
        "different publication on measurement branch",
    )
    queries = calls(bundle, GENESIS)
    check(
        all(view[k] == v for k, v in info.items())
        and view["destinationBlock"] == tx["number"]
        and view["destinationHash"] == tx["block"]
        and view["calldataSha256"] == fingerprint(queries["tdh"][0])
        and view["callBytes"] == len(queries["tdh"][0])
        and view["gasEstimate"] == result["calls"]["tdh"]["gas"]
        and result["binding"] == binding
        and result["policy"] == policy(info, tx["timestamp"])
        and set(result["calls"]) == set(queries),
        "changed readout",
    )
    for index, (name, (data, value, reason)) in enumerate(queries.items(), 1):
        cost = result["calls"][name]
        check(
            cost["call_sha256"] == fingerprint(data)
            and cost["calldata"] == len(data)
            and cost["nonzero"] == len(data) - data.count(0)
            and cost["return_bytes"] == len(value or b"")
            and cost["status"] == int(reason is None)
            and cost["expected"]
            == hx(value if reason is None else keccak(reason.encode())[:4])
            and cost["number"] == tx["number"] + index
            and 21000 <= cost["gas"] <= 16_000_000
            and len(raw(cost["tx"])) == len(raw(cost["block"])) == 32,
            "different read charge or outcome",
        )
