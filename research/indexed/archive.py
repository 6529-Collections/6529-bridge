"""Retrieve exact state proofs from local mirrors and check them against the Keccak gate."""

import argparse
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from eth_abi import decode, encode

from .compile_lab import build, check, digest
from .read_paths import OPEN, openings
from .replay import install, local, selector
from .state_machine import Step, raw


# Local transport budget for a single StateProof v1 opening.
MAX_PROOF = 16_384
REJECTED = {"0x" + selector(name + "()").hex(): name
            for name in ("InvalidProof", "WrongBlock", "WrongKey")}


@dataclass(frozen=True)
class Result:
    root: bytes
    key: bytes
    block_number: int
    block_hash: str
    published_ms: int
    status: str
    failures: tuple[str, ...]
    provider: int | None = None
    proof: bytes | None = None
    value: bytes | None = None


def filename(root, key):
    """An index into a local directory. The gate still checks the full root and key."""
    check(type(root) is bytes and len(root) == 32, "expected a block root")
    check(type(key) is bytes and 2 <= len(key) <= 128, "expected a native state key")
    return digest(root + key) + ".proof"


def lookup(rpc, gate, root, key, stores, *, latest=True, oldest_ms=0):
    """Read one exact key at one observed head. Stores supply only untrusted proof bytes."""
    check(type(latest) is bool and type(oldest_ms) is int and 0 <= oldest_ms < 2**64, "read policy")
    name = filename(root, key)
    check(int(rpc("eth_chainId"), 16) == 31337, "local chain required")
    head = rpc("eth_getBlockByNumber", "latest", False)
    tag = head["number"]
    check(len(raw(head["hash"])) == 32, "missing destination block hash")
    failures = []

    def read(signature, args=b""):
        tx = {"to": gate, "data": "0x" + (selector(signature) + args).hex()}
        return raw(rpc("eth_call", tx, tag))

    def finish(status, provider=None, proof=None, value=None):
        again = rpc("eth_getBlockByNumber", "latest", False)
        check(again["number"] == tag and again["hash"] == head["hash"], "destination head changed")
        return Result(root, key, int(tag, 16), head["hash"], published, status,
                      tuple(failures), provider, proof, value)

    stamp = read("published(bytes32)", root)
    check(len(stamp) == 32, "invalid timestamp response")
    published, = decode(["uint64"], stamp)
    if not published:
        return finish("unpublished")
    if latest:
        state = read("latest()")
        check(len(state) == 384, "invalid gate state")
        if state[32:64] != root:
            return finish("superseded")
    if published < oldest_ms:
        return finish("too-old")

    for index, store in enumerate(stores):
        try:
            with (store / name).open("rb") as stream:
                proof = stream.read(MAX_PROOF + 1)
        except OSError:
            failures.append("unavailable")
            continue
        if not 0 < len(proof) <= MAX_PROOF:
            failures.append("size")
            continue
        args = encode(["bytes32", "bytes", "bytes", "uint64", "bool"],
                      [root, key, proof, oldest_ms, latest])
        try:
            reply = read(OPEN, args)
        except ValueError as exc:
            # Only known state proof refusals permit fallback. Surface RPC errors.
            error = exc.args[0]
            if not isinstance(error, dict) or error.get("code") != 3 or error.get("data") not in REJECTED:
                raise
            failures.append(REJECTED[error["data"]])
            continue
        value, = decode(["bytes"], reply)
        check(reply == encode(["bytes"], [value]), "invalid opening response")
        return finish("present" if value else "absent", index, proof, value)

    return finish("no-proof")


def exercise(rpc, profile, spec, code, mirrors):
    """Run the published two-height route on disposable Anvil, then read both copies."""
    from research.paid_relay.trial import Trial

    check(int(rpc("eth_chainId"), 16) == 31337 and rpc("eth_blockNumber") == "0x0", "fresh local chain required")
    a, b = mirrors
    check(not a.samefile(b) and not any(a.iterdir()) and not any(b.iterdir()), "two empty test directories")
    trial = Trial(rpc)
    route = spec["tests"]["two"]
    steps = [Step.load(row, route["latest"]) for row in route["steps"]]
    previous, current = steps
    check([step.height for step in steps] == [296, 304], "fixture heights")
    addresses, setup = install(profile, spec, code, trial.send)
    gate = addresses["Burst"]
    check(setup == route["setup"], "installation baseline")
    for store in mirrors:
        for step in steps:
            for item in openings(step.height):
                with (store / filename(step.root, item.key)).open("xb") as stream:
                    stream.write(item.proof)

    def fetch(step, item, stores=mirrors, **policy):
        return lookup(rpc, gate, step.root, item.key, stores, **policy)

    def verified_copy(result, item, provider):
        check(result.status == ("present" if item.value else "absent"), "unexpected presence")
        check(result.provider == provider and result.proof == item.proof and result.value == item.value,
              "unexpected response")

    check(fetch(previous, openings(previous.height)[0]).status == "unpublished", "premature read")
    for step, row in zip(steps, route["steps"], strict=True):
        cost = trial.send(step.first, 1, gate)[1] + trial.send(step.last, 2, gate)[1]
        check(cost == row["gas"] and trial.read(gate, "latest()") == step.state, "wrong publication")
        if step is previous:
            check(fetch(current, openings(current.height)[0]).status == "unpublished", "archive supplied a root")
        head = rpc("eth_blockNumber")
        for item in openings(step.height):
            for store in mirrors:
                verified_copy(fetch(step, item, [store], oldest_ms=step.native_ms), item, 0)
            # A missing directory simulates an offline first provider.
            result = fetch(step, item, [a / "offline", b])
            verified_copy(result, item, 1)
            check(result.failures == ("unavailable",), "outage fallback")
        check(rpc("eth_blockNumber") == head, "reads must not mine")

    prior = openings(previous.height)
    present, missing, record = openings(current.height)
    for item in prior:
        check(fetch(previous, item).status == "superseded", "latest policy")
        verified_copy(fetch(previous, item, latest=False), item, 0)
        expired = fetch(previous, item, latest=False, oldest_ms=previous.native_ms + 1)
        check(expired.status == "too-old", "age policy")
    # Both ratings have the same value. A proof for the wrong block must still fail.
    for item, wrong, reason in ((present, prior[0].proof, "WrongBlock"),
                                (missing, present.proof, "WrongKey"),
                                (record, record.proof[:-1], "InvalidProof")):
        path = filename(current.root, item.key)
        (a / path).write_bytes(wrong)
        result = fetch(current, item)
        verified_copy(result, item, 1)
        check(result.failures == (reason,), "wrong refusal")
        (b / path).write_bytes(b"")
        lost = fetch(current, item)
        check(lost.failures == (reason, "size") and lost.status == "no-proof" and lost.value is None,
              "missing proof must remain unresolved")
    check(trial.read(gate, "latest()") == current.state, "changed gate head")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("choice", "cached"))
    profile = parser.parse_args().profile
    spec, code = build(profile, current=True)
    with local() as rpc, TemporaryDirectory() as first, TemporaryDirectory() as second:
        exercise(rpc, profile, spec, code, (Path(first), Path(second)))
    print(profile, "verified both archives at 296 and 304, fallback and policy checks passed")


if __name__ == "__main__":
    main()
