"""New EIP-1186 openings for the same V39 source, receiver and optional simulator guard."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

import rlp
from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20.local import advance_time
from research.r20.model import START
from research.r20_action39 import evidence as ev
from research.r20_action39 import proofs, receiver, replay
from research.r20_action39.__main__ import inspect, save
from research.r20_action39_bound import checks, trial
from research.r20_action39_bound.__main__ import confirm
from research.r20_large_meter.evidence import SCHEMA, read
from research.r20_resume.archive import CONTROLLER, payload
from research.r20_resume.host import code
from research.r20_reuse import outbound as src
from research.r20_wallet31.lab import send
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import hx, raw

from .paths import snapshot, verified

BASE = "db45e30ae4418556a4407bd5ca700cc76dae26db8ff10ae14716f497892ff9b1"
BOUND = "e7e3879f657119eb788e67196c5310bfbf984fb572fe196434bf98d0041ada57"


def calldata(row):
    return hx(rlp.decode(raw(row["raw"])[1:])[7])


def baseline_files(args, inputs):
    baseline = inspect(args.sealed, BASE, inputs)
    guarded = confirm(inputs, args.bound, BOUND)
    fresh = replay.sealed(args.bound / "receipts.json", guarded["captureSHA256"])
    outputs = {}
    for name, x in baseline["branches"].items():
        d = parse((args.sealed / (name + ".json")).read_bytes())
        msg = calldata(d["transactions"][1])
        check(hx(keccak(raw(msg))) == x["success"]["calldata"], "direct bytes")
        outputs[name] = msg
    for method, key, side in (
        ("consume", "second", "direct"),
        ("valid", "atomic", "guarded"),
        ("valid", "atomic", "direct"),
        ("expiry", "atomic", "guarded"),
        ("last second", "atomic", "guarded"),
    ):
        check(calldata(fresh[method][side]["tx"]) == outputs[key], "guarded bytes")
    return outputs


def export(args):
    items = proofs.openings(args.source)
    inputs = (args.build_json, args.archive, args.receiver_json, items)
    expected = baseline_files(args, inputs)
    report, build, run, _, init, deployed, forwarder = trial.parameters(inputs)
    contracts = report["contracts"]
    rows = run["receipts"]
    helpers = [r["contract"] for r in rows[:13]]
    constructor = payload(args.archive, rows[13])
    bootstrap, start, *_ = read(SCHEMA, constructor[-63 * 32 :])
    check(bootstrap == src.PIN == keccak(encode([SCHEMA[1]], [start])), "bootstrap")
    first, later = items
    proofs_by_name = {}

    def keep(label, selected, used=False, guarded=True):
        p = snapshot(rpc, contracts, helpers, guarded)
        replies = verified(p, contracts, start[4], selected, used)
        proofs_by_name[label] = {"proof": p, "replies": replies}
        print(label, len(replies), p["header"]["number"], flush=True)

    with chain(timestamp=START // 1000) as rpc:
        _, storage, snap, packet = replay.replay(rpc, build, run, args.archive, items)
        check(rpc("evm_revert", snap), "resume first publication")
        replay.current(rpc, items, 1)
        receiver.deploy(rpc, init, deployed)
        advance_time(rpc, checks.EARLY - 1)
        keep("receiverOnly", first, guarded=False)
        creation = send(rpc, None, forwarder["bytecode"]["object"], seat=8)
        check(
            creation["contractAddress"] == checks.FORWARDER
            and code(rpc, checks.FORWARDER, "latest")
            == contracts["forwarder"]["codeHash"],
            "guard",
        )
        keep("ready", first)
        start_snap = rpc("evm_snapshot")
        good = send(rpc, checks.FORWARDER, expected["atomic"], seat=2)
        ev.effect(good["logs"], later, True)
        keep("delivered", later, used=True)
        check(rpc("evm_revert", start_snap), "restore unused")
        start_snap = rpc("evm_snapshot")
        advance_time(rpc, ev.LAST)
        keep("last", first)
        advance_time(rpc, ev.EXPIRED)
        keep("expired", first)
        check(rpc("evm_revert", start_snap), "restore before separate update")
        advance = payload(args.archive, rows[-2])
        check(read(["bytes"], advance[4:]) == (packet,), "advance input")
        receipt = send(rpc, CONTROLLER, hx(advance), seat=1)
        ev.publication(receipt["logs"], later)
        check(receiver.stores(rpc)[0] == storage, "later storage")
        keep("published", later)
        receipt = send(rpc, receiver.APPLICATION, expected["second"], seat=2)
        ev.effect(receipt["logs"], later, False)
        keep("consumed", later, used=True)
        advance_time(rpc, ev.EXPIRED)
        keep("expiredUsed", later, used=True)
    out = args.output
    data = {
        "contexts": {
            k: {
                "chainId": "31337",
                "verifierVersion": 39,
                "header": v["proof"]["header"],
            }
            for k, v in proofs_by_name.items()
        },
        "sealed": BASE,
        "bound": BOUND,
        "requests": expected,
        "advance": hx(advance),
        "evidence": [
            {"observation": hx(o.abi), "stateProof": hx(o.proof)} for o in items
        ],
    }
    out.mkdir()
    for name, p in proofs_by_name.items():
        data["contexts"][name]["capture"] = save(out / (name + ".json"), p)
    print(
        "verified",
        sha256(constructor).hexdigest(),
        "pin",
        save(out / "pins.json", data),
    )


def main():
    parser = ArgumentParser(description=__doc__)
    for name in (
        "source",
        "build_json",
        "archive",
        "receiver_json",
        "sealed",
        "bound",
        "output",
    ):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    check(not args.output.exists(), "fresh output directory")
    export(args)


if __name__ == "__main__":
    main()
