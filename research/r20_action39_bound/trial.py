"""Two targets, same request bytes, new local Prague chain and no live addresses."""

from eth_hash.auto import keccak

from reader.codec import check
from research.r20.local import advance_time
from research.r20.model import START
from research.r20_action39 import evidence as ev
from research.r20_action39 import receiver, replay
from research.r20_resume.host import code
from research.r20_reuse import outbound as src
from research.r20_wallet31.__main__ import error
from research.r20_wallet31.lab import send
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import hx, raw

from . import build, checks


def install(rpc, init, deployed, forwarder):
    receiver.deploy(rpc, init, deployed)
    req = forwarder["bytecode"]["object"]
    receipt = send(rpc, None, req, seat=8)
    addr = receipt["contractAddress"]
    check(
        addr == checks.FORWARDER and code(rpc, addr, "latest") == build.RUNTIME,
        "wrong guard",
    )
    return {
        "gas": ev.quantity(receipt["gasUsed"]),
        "input": hx(keccak(raw(req))),
        "bytes": len(raw(req)),
        "deployer": receipt["from"],
    }


def attempt(rpc, label, guarded, msg):
    preview, at, rx, guard, *_ = checks.CASES.get(label, checks.FALLBACK)
    refusal = guard if guarded else rx
    expect = None if label == "expiry" else refusal
    to = checks.FORWARDER if guarded else receiver.APPLICATION
    tx = {
        "from": rpc("eth_accounts")[2],
        "to": to,
        "value": "0x0",
        "gas": hex(16_000_000),
        "data": msg,
    }
    before = checks.snapshot(rpc)
    check(ev.quantity(before["header"]["timestamp"]) == preview, "preview")
    result = rpc(
        "eth_call", tx, "latest", expected_error=error(expect) if expect else None
    )
    if not expect:
        check(result == hx(src.EVENT), "wrong result")
    rpc("evm_setNextBlockTimestamp", at)
    receipt = send(rpc, to, msg, seat=2, ok=not refusal)
    if refusal:
        rpc("eth_call", tx, "latest", expected_error=error(refusal))
    after = checks.snapshot(rpc)
    return {
        "before": before,
        "after": after,
        "blocks": ev.headers(rpc, before, after),
        "tx": ev.entry(rpc, receipt, label, refusal),
    }


def pair(rpc, label, msg, *, keep=False):
    outcomes = {}
    for side in ("direct", "guarded"):
        save = not (keep and side == "guarded")
        if save:
            snap = rpc("evm_snapshot")
        outcomes[side] = attempt(rpc, label, side == "guarded", msg)
        if save:
            check(rpc("evm_revert", snap), "restore pair")
    return outcomes


def parameters(inputs):
    result, manifest, run, artifact, init, deployed = replay.context(*inputs)
    forwarder, compiled = build.pinned()
    result["contracts"]["forwarder"] = {
        "address": checks.FORWARDER,
        "codeHash": build.RUNTIME,
    }
    result["guard"] = compiled
    del result["branches"]
    return result, manifest, run, artifact, init, deployed, forwarder


def exercise(inputs):
    _, archive, _, items = inputs
    result, manifest, run, artifact, init, deployed, forwarder = parameters(inputs)
    data = {}
    with chain(timestamp=START // 1000) as rpc:
        _, storage, snap, packet = replay.replay(rpc, manifest, run, archive, items)
        result["publishedStorage"] = storage
        result["deployment"] = install(rpc, init, deployed, forwarder)
        result["code"] = {
            role: rpc("eth_getCode", v["address"], "latest")
            for role, v in result["contracts"].items()
        }
        calls = checks.calls(artifact, forwarder, items, packet)

        # A different relay has already posted E5800. The cheaper direct claim is still usable.
        advance_time(rpc, checks.EARLY - 1)
        label = "already published"
        data[label] = pair(rpc, label, calls[label])
        data["consume"] = {"direct": attempt(rpc, "consume", False, calls["consume"])}

        check(rpc("evm_revert", snap), "restore first publication")
        replay.current(rpc, items, 1)
        check(
            install(rpc, init, deployed, forwarder) == result["deployment"],
            "different deployment",
        )
        advance_time(rpc, checks.EARLY - 1)
        for label in ("wrong payload", "wrong proposal", "other proof"):
            data[label] = pair(rpc, label, calls[label])
        original = rpc("evm_snapshot")
        data["valid"] = pair(rpc, "valid", calls["valid"], keep=True)
        data["repeat"] = pair(rpc, "repeat", calls["repeat"])
        check(rpc("evm_revert", original), "restore unused")
        advance_time(rpc, ev.LAST - 1)
        data["last second"] = pair(rpc, "last second", calls["last second"])
        advance_time(rpc, ev.LAST)
        data["expiry"] = pair(rpc, "expiry", calls["expiry"])
    result.update(checks.compare(artifact, forwarder, items, packet, result, data))
    return result, data
