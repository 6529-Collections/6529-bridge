"""Fresh operator processes with RPC confined to the rehearsal's Anvil child."""

from multiprocessing import get_context
from time import perf_counter, sleep

from reader.codec import check
from research.long_link.archive import bootstrap
from research.long_link.meter import attest, local
from tools.r19 import recovery_cost as rc
from tools.r19.compact_cost import RATE, SEE, Local, elapsed
from tools.r19.sepolia import raw

from .schedule import ARTIFACTS, MARKER, artifact, play

READ = {
    "eth_accounts",
    "eth_getCode",
    "eth_blockNumber",
    "eth_chainId",
    "eth_call",
    "eth_getTransactionReceipt",
    "eth_getBlockByNumber",
}


def worker(pipe, *params):
    def rpc(method, *args, expected_error=None):
        pipe.send((method, args, expected_error))
        ok, result = pipe.recv()
        if not ok:
            raise ValueError(result)
        return result

    try:
        res = play(rpc, *params)
        pipe.send(("result", res, None))
    finally:
        pipe.close()


def process(rpc, start, artifacts, sources, target, seat, intercept=None):
    """Pass only pinned inputs and a private transport. Never pass a cursor."""
    ctx = get_context("spawn")
    broker, child = ctx.Pipe()
    p = ctx.Process(
        target=worker, args=(child, start, artifacts, sources, target, seat)
    )
    started = perf_counter()
    sender = rpc("eth_accounts")[seat]
    p.start()
    child.close()
    calls = 0
    first_receipt = None
    try:
        while True:
            check(broker.poll(120), "operator unresponsive")
            method, args, err = broker.recv()
            if method == "result":
                report = args
                break
            calls += 1
            if calls == 1:
                first = elapsed(started)
            if method == "eth_sendTransaction":
                (tx,) = args
                check(
                    set(tx) == {"from", "to", "gas", "data"}
                    and tx["from"] == sender
                    and tx["to"] == SEE
                    and tx["gas"] == hex(RATE)
                    and len(raw(tx["data"])) <= 130000,
                    "wrong local destination",
                )
                if intercept and intercept(tx):
                    broker.send((True, None))
                    continue
            else:
                check(method in READ, "unsupported rehearsal request")
            try:
                answer = rpc(method, *args, expected_error=err)
            except ValueError as exc:
                broker.send((False, str(exc)))
            else:
                if (
                    method == "eth_getTransactionReceipt"
                    and answer
                    and first_receipt is None
                ):
                    first_receipt = elapsed(started)
                broker.send((True, answer))
        p.join(10)
        check(p.exitcode == 0, "operator did not stop cleanly")
    finally:
        broker.close()
        if p.is_alive():
            p.terminate()
            p.join()
        p.close()
    report.update(
        startupToFirstRpcMs=first,
        firstReceiptMs=first_receipt,
        wallMs=elapsed(started),
        rpcCalls=calls,
    )
    print(
        f"Operator {seat}: {target} days, {report['status']}, {len(report['deliveries'])} deliveries, "
        f"{report['wallMs'] / 1000:.2f} s",
        flush=True,
    )
    return report


def rehearse(start, original, year, packed, work, target, idle_ms):
    artifacts = original / "marker/work/foundry-out"
    for name in ARTIFACTS:
        artifact(artifacts, name)
    split = [("split", year)]
    absent = [("split", work / "offline-a"), ("packed", work / "offline-b")]
    fallback = [absent[0], ("packed", packed)]
    stop = 12 if target == 30 else 182
    pending = []
    counter = 0
    failure_at = None

    def drop(tx):
        nonlocal counter, failure_at
        counter += 1
        if counter == stop + 1:
            failure_at = perf_counter()
            pending.append(tx)
            return True
        return False

    with local() as rpc:
        v = Local(bootstrap(start), rpc, 0, artifacts, recovery=True)
        attest(rpc, v.receipts)
        check(
            [r["receiptSha256"] for r in v.receipts]
            == [MARKER["receipts"][k] for k in ("first", "last")],
            "deployment mismatch",
        )
        check(len(set(rpc("eth_accounts")[:2])) == 2, "need two local senders")
        log = {"target": target, "deploy": v.receipts}

        def launch(sources, days, seat, hook=None):
            return process(rpc, start, artifacts, sources, days, seat, hook)

        a = log["first"] = launch(split, target, 0, drop)
        check(
            a["status"] == "lost"
            and len(a["deliveries"]) == stop
            and len(pending) == 1,
            "interruption did not trigger",
        )
        station = rpc("eth_blockNumber")
        clock = perf_counter()
        sleep(idle_ms / 1000)
        log["quietMs"] = elapsed(clock)
        check(rpc("eth_blockNumber") == station, "unexpected local progress")
        if target == 30:
            empty = log["noSources"] = launch(absent, target, 1)
            check(
                empty["status"] == "waiting"
                and not empty["deliveries"]
                and rpc("eth_blockNumber") == station,
                "progress without an archive",
            )

        def race(tx):
            if pending:
                # The first successful replacement tx has already landed when
                # its next send arrives. Release the old, delayed request.
                if rpc("eth_blockNumber") == station:
                    check(
                        tx["data"] == pending[0]["data"],
                        "fresh operator chose a different input",
                    )
                    return False
                item = pending.pop()
                prior = rc.origin(v)
                dup = rc.duplicate(v, item["data"], 1, True)
                attest(rpc, [dup])
                check(
                    rc.origin(v) == prior
                    and dup["sender"] == item["from"]
                    and dup["calldata"] == a["delayed"],
                    "late replay changed state",
                )
                log["duplicate"] = dup
            if target == 30 and "short" not in log and tx["data"].startswith(advance):
                # This independent caller sees the same chain after B's preview.
                short = log["short"] = launch([("packed", packed)], 7, 0)
                check(
                    short["status"] == "published" and len(short["deliveries"]) == 1,
                    "short publication",
                )
            return False

        advance = "0x8227531f"
        log["delayToFallbackLaunchMs"] = elapsed(failure_at)
        b = log["second"] = launch(fallback, target, 1, race)
        check(
            not pending
            and b["status"] == "published"
            and b["resume"]["preparedThrough"] == stop,
            "replacement did not resume",
        )
        check(
            [r["status"] for r in b["attempts"]] == ["unavailable", "ready"],
            "missing fallback",
        )
        check(
            log["duplicate"]["calldata"] == b["deliveries"][0]["calldata"],
            "replacement evidence differs",
        )
        final = rpc("eth_blockNumber")
        retry = log["retry"] = launch(absent, target, 0)
        check(
            retry["status"] == "current"
            and not retry["deliveries"]
            and rpc("eth_blockNumber") == final,
            "extra publication",
        )
        log["lastBlock"] = int(final, 16)
        return log
