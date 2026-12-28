"""Compare the optional precheck to PairRecord on sealed action-c inputs."""

import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20 import local
from research.r20.model import START, ZERO
from research.r20_reuse import one_call as current
from research.r20_reuse import outbound as src
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab

ORIGINAL = "PairRecord"
CHECKED = "CheckedPairRecord"
RUNTIME = "0x748b3aebbeefd2245ece82a9c48241ca264b18cbc48549b574a5ec8778a9eccd"
REFERENCE = "235442fa1b4384092a29c043faa4a396b8fc089611c8d1de69d3545188f688b0"
CREATION = {
    ORIGINAL: "9b6c87239b0c1a295a997bd426c2f114376e1fbca68c5cd5a153a8b5969d6c39",
    CHECKED: "ddc9d8de4beb13be36d96887032c4b63bc198729ad8835473892460d6093ba10",
}
MODES = ("single", "ready", "published")


def inputs(options):
    data = options.reference.read_bytes()
    check(sha256(data).hexdigest() == REFERENCE, "wrong reference")
    ref = parse(data)
    check(
        ref["profile"] == src.PROFILE
        and ref["seal"] == src.CLOSED
        and ref["pin"] == hx(src.PIN)
        and ref["event"] == hx(src.EVENT),
        "different source",
    )
    for name, digest in CREATION.items():
        path = options.helpers / (name + ".sol") / (name + ".json")
        bytecode = raw(parse(path.read_bytes())["bytecode"]["object"])
        check(keccak(bytecode).hex() == digest, "wrong helper artifact")
    return ref["runs"]


def roots(lab):
    return {
        name: lab.rpc("eth_getProof", addr, [], "latest")["storageHash"]
        for name, addr in lab.addresses.items()
    }


class CheckedLab(Lab):
    """Check rollback across every deployed contract, including the current receiver."""

    def push(self, name, method, *args, **kwargs):
        refused = kwargs.get("refused")
        verify_rollback = refused and method in ("publish", "consume")
        before = roots(self) if verify_rollback else None
        result = super().push(name, method, *args, **kwargs)
        row = self.receipts[-1]
        if verify_rollback:
            check(
                roots(self) == before and not result[1],
                "failed transaction changed storage or emitted logs",
            )
            row["unchangedStorage"] = before
        if method == "constructor" and name in CREATION:
            row["runtimeBytes"] = len(result[0])
            row["initBytes"] = len(raw(self.artifacts[name]["bytecode"]["object"]))
        return result


def normalized(run, name):
    return {k.replace(name, ORIGINAL): v for k, v in run.items()}


def trial(loaded, action, options, mode, name, baseline):
    with (
        patch.object(current, "TARGET", name),
        patch.object(current, "Lab", CheckedLab),
    ):
        result = current.run(loaded, action, options, mode)
    check(
        result["observations"] == baseline["observations"]
        and result["proposed"] == baseline["proposed"]
        and normalized(result["destination"]["addresses"], name)
        == baseline["destination"]["addresses"],
        "different request or destination",
    )
    for contract, expected in baseline["runtime"].items():
        if contract == ORIGINAL and name == CHECKED:
            check(result["runtime"][name] == RUNTIME, "different precheck runtime")
        else:
            check(
                result["runtime"][contract] == expected, "different deployed dependency"
            )
    for got, prior in zip(result["receipts"], baseline["receipts"], strict=True):
        check(
            got["action"].replace(name, ORIGINAL) == prior["action"]
            and all(
                got[k] == prior[k]
                for k in ("sender", "accepted", "refused", "preview", "seat")
            ),
            "different outcome",
        )
        variant = got["action"].startswith(CHECKED + ".")
        if got["action"] != CHECKED + ".constructor":
            check(
                all(got[k] == prior[k] for k in ("size", "calldata", "nonzero")),
                "different submitted bytes",
            )
        if not variant:
            check(got["gas"] == prior["gas"], "different reference gas")
        if "events" in prior:
            check(got["events"] == prior["events"], "different successful events")
    return {
        k: result[k]
        for k in (
            "receipts",
            "runtime",
            "observations",
            "proposed",
            "fromOldCheckpointToAction",
            "destination",
        )
    }


def extra(loaded, action, options):
    """Same uninstalled request before expiry and at the first expired second."""
    with chain(timestamp=START // 1000) as rpc:
        lab = CheckedLab(rpc, options.archive)
        walk = current.setup(lab, loaded, options.artifacts, options.helpers)
        lab.push(
            CHECKED,
            "constructor",
            lab.addresses[current.COURIER],
            lab.addresses[local.APP],
        )
        for i, slot in enumerate(range(264, 5760, 288)):
            current.clock(lab, slot + 23)
            prior = walk.advance(slot, 1 + i % 2)
        _, request = current.plan(loaded, action, prior)
        req, obs, _, payload, proof = request
        current.clock(lab, 5799)
        start = len(lab.receipts)

        def rejected(args, reason):
            for name in (ORIGINAL, CHECKED):
                lab.push(name, "publish", *args, seat=1, refused=reason)
            check(
                lab.receipts[-1]["calldata"] == lab.receipts[-2]["calldata"],
                "different control data",
            )

        rejected((req, obs, bytes([2]) * 32, payload, proof), "WrongKey()")
        rejected((*request[:-1], proof[:-1]), "InvalidProof()")
        local.advance_time(rpc, (action.end + 999) // 1000)
        rejected(request, "NotUsable()")
        check(
            lab.call(current.NAME, "table", src.DAY) == ZERO * 6
            and lab.call(current.NAME, "observation", req[1]) == ZERO
            and lab.call(local.APP, "records", action.event_id) == ZERO,
            "effect on refusal",
        )
        return lab.receipts[start:]


def costs(a, b):
    check(a["refused"] == b["refused"], "different revert")
    if a["refused"] in (
        "NotUsable()",
        "WrongAction()",
        "WrongBlock()",
        "WrongKey()",
        "InvalidProof()",
    ):
        # These rejections are now at the transaction's Prague calldata floor.
        check(
            b["gas"] == 21000 + 10 * (b["size"] + 3 * b["nonzero"]) < a["gas"],
            "different rejection cost",
        )
    return {
        "result": a["refused"] or a["action"].split(".")[-1],
        "original": a["gas"],
        "checked": b["gas"],
        "saved": a["gas"] - b["gas"],
        "bytes": [a["size"], b["size"]],
    }


def compare(loaded, action, options, reference):
    trials = {}
    savings = {}
    for mode in MODES:
        runs = {
            name: trial(loaded, action, options, mode, name, reference[mode])
            for name in CREATION
        }
        trials[mode] = runs
        original, checked = (runs[name]["receipts"] for name in CREATION)
        savings[mode] = [
            costs(a, b)
            for a, b in zip(original, checked, strict=True)
            if a["action"].startswith(ORIGINAL + ".")
        ]
        print(mode, savings[mode], flush=True)
    controls = extra(loaded, action, options)
    savings["controls"] = [
        costs(a, b) for a, b in zip(controls[::2], controls[1::2], strict=True)
    ]
    print("controls", savings["controls"], flush=True)
    return {
        "reference": REFERENCE,
        "source": src.CLOSED,
        "profile": src.PROFILE,
        "pin": hx(src.PIN),
        "event": hx(src.EVENT),
        "trials": trials,
        "controls": controls,
        "costs": savings,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    for field in ("archive", "helpers", "artifacts", "reference", "output"):
        cli.add_argument("--" + field, type=Path, required=True)
    options = cli.parse_args()
    check(
        not options.output.exists()
        and shutil.disk_usage(options.output.parent).free > 19 * 2**30,
        "existing output or disk reserve",
    )
    reference = inputs(options)
    loaded, action = src.load(options.source)
    print("matched action-c", src.CLOSED, flush=True)
    result = compare(loaded, action, options, reference)
    with options.output.open("x", encoding="utf8", newline="\n") as f:
        json.dump(result, f, sort_keys=True, indent=2)
        f.write("\n")
    print(sha256(options.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
