"""Separate speculative local work, checked Ethereum finality and post-finality work."""

from hashlib import sha256
from time import perf_counter_ns

from eth_hash.auto import keccak

from ethproof import sepolia_rotation as rotation
from ethproof import sepolia_status as status
from ethproof.receipts import _rlp
from ethproof.sepolia_cli import hx
from reader.codec import check, num
from research import status_snapshot as snapshot
from tools.r19 import status_cost

WITNESS = "100d11808dd32e5527e4f8b4da61f663747a8be65114724ff9477c44561f2643"
INPUTS = {
    "snapshot": snapshot.SNAPSHOT_SHA256,
    "bundle": snapshot.BUNDLE_SHA256,
    "observation": "e5bf430c2304267001bf379cfa1a56dcf8621ff12602918b65a971d6a732be92",
    "policy": "4d30f1257d134d3c63d25eba60e870e1f75a8a24c44a07cb094b06a502066106",
}


def pins(checkpoint):
    check(
        checkpoint == snapshot.CHECKPOINT == hx(rotation.START_ROOT)
        and rotation.START_SLOT == 11_845_632,
        "different host checkpoint",
    )
    check(
        hx(status.SOURCE) == snapshot.BRIDGE
        and hx(status.SOURCE_CODE) == snapshot.CODE
        and hx(status_cost.PIN) == snapshot.BOOTSTRAP
        and hx(status.HEAD) == snapshot.HEAD
        and status.AS_OF_SLOT == 11_859_681,
        "different deployment or capture",
    )
    check(sha256(status.FILE.read_bytes()).hexdigest() == WITNESS, "different witness")


def _speculate(headers, paths):
    """No checked beacon head here. Only a private, single-call payload cache."""
    selected = {}
    for height, _, _ in status.CALLS:
        header = _rlp(headers[status.LAST - height])
        check(len(header) == 23 and num(header[8]) == height, "candidate header")
        selected[height] = header
    _, payloads = status._calls(selected, paths[:12])
    # Even these paths and receipts are opened again after canonical finality.
    return keccak(headers[0]), tuple(payloads), status._outcome(payloads)


def _inputs(head, source):
    """In-memory counterpart of research.status_snapshot.replay after authentication."""
    _, state = snapshot._latest(source)
    destination = {
        "chainId": "11155111",
        "bridge": snapshot.BRIDGE,
        "ethereumBlock": hx(head.block_hash),
    }
    files = {
        "snapshot": snapshot._json(
            {
                **destination,
                "state": state,
                "ethereumTimeMs": str(head.timestamp * 1000),
                "verifiedAtMs": str(snapshot.VERIFIED_MS),
            }
        ),
        "observation": snapshot._json(
            {
                **destination,
                "receiptAtMs": str(snapshot.RECEIPT_MS),
                "observedAtMs": str(snapshot.VERIFIED_MS),
            }
        ),
        "policy": snapshot._json(
            {
                "maxAgeMs": "1800000",
                "sameUtcDay": True,
                "tdhWallet": snapshot.WALLET,
            }
        ),
        "bundle": snapshot._bundle(state),
    }
    check(
        {k: sha256(v).hexdigest() for k, v in files.items()} == INPUTS,
        "different SDK inputs",
    )
    return {k: v.decode("ascii") for k, v in files.items()}


def _authenticate(checkpoint, prefetch):
    """Return only historical SDK inputs and timings, after every proof succeeds."""
    start = perf_counter_ns()
    pins(checkpoint)
    update, headers, paths = status._load()
    check(len(headers) == 31 and len(paths) == 24, "incomplete witness")
    loaded = perf_counter_ns()
    store, _ = rotation.replay()
    check(store.period == 1447, "different starting period")
    prior = perf_counter_ns()
    cache = _speculate(headers, paths) if prefetch else None
    before = perf_counter_ns() if prefetch else prior
    final = rotation.advance(store, update, current_slot=status.AS_OF_SLOT).head
    bits = update["data"]["sync_aggregate"]["sync_committee_bits"]
    check(
        final.slot == 11_859_616
        and final.root == status.FINAL_ROOT
        and final.execution_hash == status.HEAD == keccak(headers[0])
        and int(bits, 16).bit_count() == 461,
        "different finalized head",
    )
    matched = perf_counter_ns()  # Comparable to the reader's 18:16:17.743 milestone.
    head, history = status._history(final, headers)
    linked = perf_counter_ns()
    calls, payloads = status._calls(history, paths[:12])
    receipts = perf_counter_ns()
    if cache is not None:
        candidate, tentative, outcome = cache
        check(
            candidate == head.block_hash and tentative == tuple(payloads),
            "different candidate",
        )
    else:
        outcome = status._outcome(payloads)
    logs, words, digest, _ = outcome
    check(tuple(c.logs for c in calls) == logs, "different receipt events")
    native = perf_counter_ns()
    source = status._storage(
        head.state_root, status.SOURCE, status.SOURCE_CODE, range(22, 31), paths[12:22]
    )
    app = status._storage(head.state_root, status.APP, status.APP_CODE, [0], paths[22:])
    check(source == words and app == (digest,), "different stored result")
    checked = perf_counter_ns()
    inputs = _inputs(head, source)
    handoff = perf_counter_ns()
    return (
        inputs,
        {
            "load": loaded - start,
            "priorFinality": prior - loaded,
            "speculation": before - prior,
            "finalityAndMatch": matched - before,
            "headers": linked - matched,
            "transactionsAndReceipts": receipts - linked,
            "nativeAndEvents": native - receipts,
            "accountsAndStorage": checked - native,
            "transactionsReceiptsAndStorage": receipts - linked + checked - native,
            "postMatchEvidence": checked - matched,
            "handoff": handoff - checked,
        },
        matched,
        start,
    )
