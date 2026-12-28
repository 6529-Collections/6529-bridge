"""Measure a cold or prepared read, submitting nothing and enforcing the original expiry."""

import json
from time import perf_counter_ns as now

from ethproof import _unique
from ethproof import sepolia_rotation as rotation
from ethproof import sepolia_status as status
from ethproof.receipts import _rlp
from reader.codec import check
from research.ready_snapshot.bench import _resident
from research.ready_snapshot.replay import _inputs, pins

from .pages import (
    BEACON,
    EXECUTION,
    PAGE,
    Index,
    Receiver,
    load,
    request,
    same,
    transfer,
)


def authenticate(store, body, update):
    """Finality and all execution, native and storage checks precede any handoff."""
    same(body, EXECUTION)
    same(update, BEACON)
    headers, nodes, offsets = _rlp(body)
    parsed = json.loads(update.decode("utf8"), object_pairs_hook=_unique)
    result = status._verify(store, parsed, headers, status._paths(nodes, offsets))
    check(
        result.participants == 461 and result.head.block_hash == status.HEAD,
        "unexpected head",
    )
    return _inputs(result.head, result.source_words)


def handoff(worker, store, body, update):
    inputs = authenticate(store, body, update)
    checked = now()
    worker.stdin.write(json.dumps(inputs).encode("ascii") + b"\n")
    worker.stdin.flush()
    ack = worker.stdout.readline(128)
    check(
        ack.rstrip(b"\n").isdigit(), "SDK did not confirm the pinned historical refusal"
    )
    return checked, now(), int(ack)


def headroom(elapsed_ns):
    """Separate hypothetical native times. Never used as the SDK observation clock."""
    check(type(elapsed_ns) is int and elapsed_ns >= 0, "invalid elapsed time")
    remaining = {}
    for delay in (12, 24, 36, 60):
        margin = (1800000 - 720000 - delay * 1000 - 1049743) * 1_000_000 - elapsed_ns
        remaining[str(delay)] = {"withinLimit": margin >= 0, "marginNs": margin}
    return remaining


def trial(worker, packets, rate, wait, prepared, interrupted):
    # The prior independently pinned committee is already available in both cases.
    store, _ = rotation.replay()
    check(store.period == 1447, "prior period")

    def receive(position):
        index, data = packets[position]
        return transfer(index, data, rate, wait, interrupted and position == 0)

    start = now()
    if prepared:
        body, attempts = receive(0)
    elif interrupted:
        # Only the first sender has had time to send anything before the update.
        index, data = packets[0]
        reader = Receiver(index)
        attempts = [request(reader, data, 8 * PAGE + 3072, rate, wait)]
        check(len(reader.pages) == 8, "partial progress")
    ready = now()
    update, last = receive(1)
    received = now()
    if interrupted and not prepared:
        attempts.append(request(reader, data, len(data), rate, wait))
        body = reader.complete()
    elif not prepared:
        body, attempts = receive(0)
    delivered = now()
    checked, done, sdk = handoff(worker, store, body, update)
    return {
        "prepared": prepared,
        "switched": interrupted,
        "bytesPerSecond": rate,
        "waitPerResponseMs": round(1000 * wait),
        "execution": attempts,
        "finality": last,
        "timingNs": {
            "beforeUpdate": ready - start,
            "update": received - ready,
            "lateEvidence": delivered - received,
            "allChecks": checked - delivered,
            "sdkRoundTrip": done - checked,
            "sdkInside": sdk,
            "afterAvailability": done - ready,
            "total": done - start,
        },
        "illustrative": headroom(done - ready),
        "historicalReady": False,
    }


def run(checkpoint, sdk, rates, wait_ms):
    pins(checkpoint)
    check(
        1 <= len(rates) <= 4
        and len(set(rates)) == len(rates)
        and all(8 <= r <= 4096 for r in rates)
        and 0 <= wait_ms <= 1000,
        "require 1-4 distinct rates at 8-4096 KiB/s and a wait of 0-1000 ms",
    )
    data = load()
    packets = tuple(
        (Index.for_bytes(part, digest), part)
        for part, digest in zip(data, (EXECUTION, BEACON), strict=True)
    )
    with _resident(sdk.resolve(strict=True)) as worker:
        trial(worker, packets, 0, 0, False, False)  # Discard the warmup.
        results = [
            trial(worker, packets, rate * 1024, wait_ms / 1000, prepared, switched)
            for rate in rates
            for prepared, switched in (
                (False, False),
                (True, False),
                (True, True),
                (False, True),
            )
        ]
    return {
        "checkpoint": checkpoint,
        "execution": EXECUTION,
        "update": BEACON,
        "ready": False,
        "samples": results,
    }
