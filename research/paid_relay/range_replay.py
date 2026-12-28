"""Optional local replay with the sealed larger proof and exact archived verifier builds."""
import argparse
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE, MODULES, check, verified
from research.indexed.replay import local, selector
from research.indexed.conformance import PREPARE
from research.indexed.state_machine import Step, raw, word
from .cycle import compare
from .budget import FRESH_PROOF, GAS
from .latency import RANGE, RANGE_SHA
from .trial import ARGS, Trial, call


def pack(trial, address, bill, proof, nodes, step):
    """Use the pinned verifier's opening preview and the installed depth-12 table."""
    program = raw(json.loads(verified(RANGE, RANGE_SHA))["terminal"]["program"])
    return pack_calls(trial, address, step, proof, nodes, program, 28, bill["paths"]["offset"],
                      *map(raw, bill["wire"]))


def pack_calls(trial, address, step, proof, nodes, program, levels, offset, a, b, *, table_depth=12):
    """Use exactly the roots and opening indices requested by this verifier."""
    check(levels in (28, 32) and len(program) == 32, "preview profile")
    public = keccak(program + step.claim[:32])
    preview = call("verifyStage3(bytes32,bytes32,bytes32,uint256,uint256,bytes)", nodes[32:64],
                   raw("2a0ed15ecffe67b185bcad5f81a56a6d61074cdd4fe253822167719c82ae3f8c"),
                   raw("5febc29705915886c2410529d9c5c5ef0a83c77517f2e47d066e4d9bf21a18b4"),
                   int.from_bytes(public[:16], "little"), int.from_bytes(public[16:], "little"), proof)
    try:
        trial.rpc("eth_call", {"to": address, "data": "0x" + preview.hex()}, "latest")
    except ValueError as error:
        reply = raw(error.args[0]["data"])
        check(reply[:4] == selector("OpeningRequired(uint256,bytes)"), "opening preview")
        tail, full = decode(["uint256", "bytes"], reply[4:])
    else:
        raise ValueError("expected a new opening")
    off = len(proof) - tail
    k = (len(full) - 96) // 128
    check(1 <= k <= 24 and len(full) == 96 + k * 128 and off == offset and 0 < off < len(proof), "frame layout")
    queries = [int.from_bytes(full[i:i+32], "big") for i in range(96, 96+32*k, 32)]
    check(queries == sorted(set(queries)) and queries[-1] < 1 << levels, "queries")
    frame = (full[:96] + b"".join(x.to_bytes(4, "big") for x in queries) +
             full[96+32*k:96+96*k] + keccak(full[96+96*k:]))
    indices = [(1 << levels) + q for q in queries]
    extra, keep = bytearray(), 0
    for depth in range(levels, 0, -1):
        siblings = [i ^ 1 for i in reversed(indices) if i ^ 1 not in indices]
        if depth <= table_depth:
            for j in siblings:
                extra.extend(nodes[32*j:32*j+32])
        else:
            keep += len(siblings)
        indices = sorted({i >> 1 for i in indices})
    end = off + 2 + 32 * int.from_bytes(proof[off:off+2], "big")
    cut = off + 2 + 32 * keep
    check(proof[cut:end] == extra and proof[off:off+2] == proof[end:end+2], "installed path")
    second = end + end - off
    record = keep.to_bytes(2, "big") + proof[off+2:cut] + proof[end:second]
    short = proof[:off] + proof[second:]
    check(cut <= end and second < len(proof), "truncated opening")
    types = PREPARE if step.height == 296 else ARGS
    args = decode(types, a[4:])
    report, _ = decode(["bytes", "bytes"], b[4:])
    return a[:4] + encode(types, [*args[:-2], frame, record]), call("confirm(bytes,bytes)", report, short)


WARM_296 = "d46a9c2b4375efe7e87407f1b4887db1651a3c1b3be7796d4aeb5284cdc47c62"
WARM_304 = "3a4b7e9406eb5d67ca7bd8423f9bf76a5fb4bc7a1a95b9aa9895dc43aeefd5a6"


EIGHT = ("dab3ea91c0d3870e0bfadf0518a5c063464140d5934da653d6f26da40d12154f",
         "d0655bb148f52bb18288aaefe0cdb2972967b6d38b3d12b287eafdcb2f130b87")


def paired_run(fresh):
    """Use measured process durations. Earlier work is from a different run."""
    from .latency import range_jobs
    from .proving_cost import JOBS, JOBS_SHA

    jobs = range_jobs(json.loads(verified(JOBS, JOBS_SHA)), json.loads(verified(RANGE, RANGE_SHA)))
    prior = sum(job["ms"] for job in jobs[:-2] if not job["reused"])
    check((prior, jobs[-2]["ms"], jobs[-1]["ms"]) == (3_537_968, 491_547, 273_875), "job timings")
    stages = []
    for directory, artifact, pin in [
        (fresh.parent / "joint-s2-eight", "s2.bin",
         "d661235642fdb27c92fb856970685210b259acfa173d541d2b18ccaa5df67309"),
        (fresh, "proof.bin", "be2af05f95513fcb82b1de5ce8e2b87e7dcd57254d754b9730ae116f2faa7341")
    ]:
        receipt = json.loads(verified(directory / "result.json", pin))
        check(receipt["exit"] == 0 and len(receipt["cpus"]) == 8, "run status")
        material = verified(directory / artifact, receipt["sha256Files"][artifact])
        stages.append(round(receipt["seconds"] * 1000))
    return material, dict(earlierArchivedMs=prior, freshStagesMs=stages, mixedSerialMs=prior + sum(stages))


def replay(folder, fresh, *, warm=False, eight=False, paired=False):
    check(not paired or not (warm or eight), "one proving profile per run")
    check(not eight or warm, "eight requires paired inputs")
    archive = json.loads(verified(RANGE, RANGE_SHA))
    data = json.loads(verified(folder / "two-clean-1.json", archive["archives"]["delivery"]))
    build = json.loads(verified(folder / "build.json", data["chain"]["verifierBuild"]))
    gate = json.loads(verified(folder / "gate.json", data["pin"]))
    left, right = EIGHT if eight else (WARM_296, WARM_304)
    first_proof = verified(fresh / "first/proof.bin", left) if warm else None
    if warm:
        fresh = fresh / "routine"
    if paired:
        proof, timings = paired_run(fresh)
    else:
        proof = verified(fresh / "proof.bin", right if warm else FRESH_PROOF)
    nodes = word(0) + verified(fresh / "fixed-through16.bin",
                               "3698f074d2af0b53475c24d9d42a8b3465db377e76f97188701bbf027da90bef")
    test = json.loads((HERE / "choice.json").read_bytes())["tests"]["two"]
    step = Step.load(test["steps"][1], test["latest"])
    check(step.state == raw(data["state"]), "different checkpoint")
    with local(timestamp=step.native_ms // 1000 + 7100) as rpc:
        trial = Trial(rpc)
        addresses = []
        setup = 0
        for name in (*MODULES, "RosterLite", "Trial", "Burst"):
            if name in MODULES:
                image = raw(build["contracts"][name]["init"])
                expected = data["chain"]["contracts"][name]
                runtime = expected["runtimeHash"]
            else:
                image = raw(gate["data"][name]["bytecode"]["object"])
                if name == "Burst":
                    image += encode(["address"] * 3, [addresses[4], addresses[5], addresses[3]])
                expected = data["apps"][name]
                runtime = expected["hash"]
            address, used = trial.send(image, 0)
            setup += used
            check(address == expected["address"]
                  and keccak(raw(rpc("eth_getCode", address, "latest"))) == raw(runtime), "runtime")
            addresses.append(address)
        for i in range(8):
            start = 32 * (4096 + 512 * i)
            branch = []
            k = 8 + i
            while k > 1:
                sibling = (k ^ 1) * 32
                branch.append(nodes[sibling:sibling + 32])
                k >>= 1
            page = call("install(uint256,bytes,bytes32[])", i, nodes[start:start + 16384], branch)
            setup += trial.send(page, (i + 1) % 3, addresses[3])[1]
        check(setup == data["setup"], "setup")
        address = addresses[-1]
        first, last = data["bills"]
        if warm:
            prior = Step.load(test["steps"][0], test["latest"])
            packets = pack(trial, address, first, first_proof, nodes, prior)
            boot = sum(trial.send(payload, i, address)[1] for i, payload in enumerate(packets))
            check(trial.read(address, "latest()") == prior.state, "initial state")
        else:
            boot = sum(trial.send(raw(payload), i, address)[1] for i, payload in enumerate(first["wire"]))
            check(boot == first["total"], "prior checkpoint")
        parent = trial.read(address, "accepted()")
        statement = keccak(trial.read(address, "domain()") + parent + step.claim)
        saved = rpc("evm_snapshot")
        rpc("evm_setNextBlockTimestamp", step.native_ms // 1000 + 7200)
        old = sum(trial.send(raw(x), i, address)[1] for i, x in enumerate(last["wire"]))
        check(old == last["total"] and trial.read(address, "latest()") == step.state, "archive")
        check(rpc("evm_revert", saved), "reset")
        prepare, confirm = pack(trial, address, last, proof, nodes, step)
        prep = trial.send(prepare, 1, address)[1]
        check(trial.read(address, "pending(bytes32)", statement) == word(1), "expected target")
        snap = rpc("evm_snapshot")
        rpc("evm_setNextBlockTimestamp", step.native_ms // 1000 + 7200)
        direct = prep + trial.send(confirm, 2, address)[1]
        check(trial.read(address, "latest()") == step.state, "direct gas or root")
        check(rpc("evm_revert", snap), "restore")
        result = compare(trial, address, step, parent, statement, last=confirm)
        total = prep + result["scenarios"]["scheduled"]["confirmedGas"]
        check(total == prep + result["scenarios"]["accelerated"]["confirmedGas"], "route")
        if paired:
            result["timings"] = timings
            check((boot, direct, total) == (6_372_943, 5_969_851, 6_060_830),
                  ("paired cost", boot, direct, total))
        elif eight:
            check((boot, direct, total) == (6_332_442, 5_968_182, 6_059_186),
                  ("eight CPU cost", boot, direct, total))
        elif warm:
            check((boot, direct, total) == (6_348_864, 5_992_585, 6_083_964), ("warm cost", boot, direct, total))
        else:
            check(total == GAS["range"] and direct == 5_966_206, "range budget")
        return dict(profile="range", gateGas=setup, initialGas=boot, prepGas=prep, paidUpdateGas=total,
                    directGas=direct, **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("builds", type=Path)
    parser.add_argument("terminal", type=Path)
    parser.add_argument("--warm", action="store_true")
    parser.add_argument("--eight", action="store_true")
    parser.add_argument("--paired", action="store_true")
    args = parser.parse_args()
    print(json.dumps(replay(args.builds, args.terminal, warm=args.warm, eight=args.eight, paired=args.paired), indent=2))
