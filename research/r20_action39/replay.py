"""Reapply request bytes from the closed V39 six-seat run to disposable Anvil."""

from hashlib import sha256

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20.local import advance_time
from research.r20.model import START
from research.r20_compact.replay import REMEMBERED
from research.r20_large_meter.evidence import read
from research.r20_resume.archive import CONTROLLER, payload
from research.r20_resume.host import code, mine
from research.r20_reuse import outbound as src
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import STATE, hx, raw

from . import evidence, proofs, receiver

# Only the closed direct six-seat test is accepted.
BUILD = "da44541f4615d3398d03ea8e20c215e379b7b9bbd6338a81de2c536f1ebbda30"
RUN = "b59683ae50006c6e5e644c81d5c6f58875446fb11c5865d8a4186f75d239bda0"
PREIMAGES = {
    5776: "7e6b1de752a16fcf02561043e946922cc6001bff325361b471b617f8fc7b856e",
    5800: "3ca1799c2c1c8aae7d16ea5eebf9ee1262115fe2c6c8320d4ca40e170f232ddc",
}


def sealed(path, pin):
    content = path.read_bytes()
    check(sha256(content).hexdigest() == pin, "input digest")
    return parse(content)


def inputs(build_path, archive):
    build = sealed(build_path, BUILD)
    run = sealed(archive / "run.json", RUN)
    check(
        run["profile"] == "action-c"
        and run["stops"] == [8]
        and len(run["receipts"]) == 72
        and run["bootstrap"] == hx(src.PIN)
        and build["seats"] == 6
        and build["version"] == run["version"] == proofs.VERSION
        and build["bootstrap"] == src.PIN.hex()
        and run["receipts"][13]["contract"] == CONTROLLER
        and all(r["seat"] in (0, 1, 2) for r in run["receipts"])
        and [p["root"] for p in run["publications"]] == list(proofs.ROOTS.values())
        and [p["commitment"] for p in run["publications"]]
        == list(proofs.PUBLISHED.values()),
        "wrong test context",
    )
    return build, run


def get(rpc, name, suffix=b""):
    data = hx(keccak(name.encode())[:4] + suffix)
    return rpc("eth_call", {"to": CONTROLLER, "data": data}, "latest")


def current(rpc, items, count):
    for i, item in enumerate(items):
        s = item.observation[0]
        check(
            get(rpc, "observation(bytes32)", s[1])
            == (proofs.PUBLISHED[item.slot] if i < count else hx(bytes(32)))
            and get(rpc, "observation(bytes32)", s[10]) == hx(bytes(32)),
            "remembered state",
        )
    if count:
        o = items[count - 1].observation
        check(
            get(rpc, "latest()")
            == get(rpc, "frontier()")
            == hx(encode([STATE], [o[0]]))
            and int(get(rpc, "supportedSlot()"), 16) == o[2],
            "public head",
        )


def replay(rpc, build, run, archive, items):
    check(rpc("eth_chainId") == hex(31337), "isolated chain")
    deployments = []
    publications = []
    snap = packet = None
    for i, row in enumerate(run["receipts"]):
        calldata = payload(archive, row)
        if row["accepted"] and calldata[:4] == keccak(b"advance(bytes)")[:4]:
            check(len(publications) == 1 and snap is None, "unexpected advance")
            current(rpc, items, 1)
            snap = rpc("evm_snapshot")
            (packet,) = read(["bytes"], calldata[4:])
        receipt = mine(rpc, row, calldata)
        check(receipt["transactionHash"] == row["tx"], "different request")
        if i < 14:
            name = row["action"].split(".")[0]
            runtime = code(rpc, row["contract"], "latest")
            check(
                runtime
                == run["runtime"][name]
                == "0x" + build["sizes"][name]["runtime"],
                "module code",
            )
            deployments.append(raw(runtime))
            if i == 13:
                check(
                    keccak(b"".join(deployments[:-1])).hex() == build["modules"]
                    and get(rpc, "bootstrap()") == hx(src.PIN),
                    "source and module pins",
                )
                current(rpc, items, 0)
        if any(log["topics"][0] == REMEMBERED for log in receipt["logs"]):
            item = items[len(publications)]
            vote = evidence.publication(receipt["logs"], item)
            anchor = evidence.entry(rpc, receipt, row["action"], None)
            block = rpc("eth_getBlockByHash", receipt["blockHash"], False)
            evidence.wire(block)
            verified = evidence.transaction(anchor, block)
            check(
                verified[3] == row["calldata"]
                and verified[4] == row["gas"]
                and verified[6] == CONTROLLER,
                "publication receipt",
            )
            publications.append(
                {
                    **vote,
                    "block": block,
                    "transaction": anchor,
                    "gas": row["gas"],
                    "bytes": row["size"],
                    "data": row["calldata"],
                }
            )
            current(rpc, items, len(publications))
    check(len(publications) == 2 and snap is not None, "both publications required")
    current(rpc, items, 2)
    storage = rpc("eth_getProof", CONTROLLER, [], "latest")["storageHash"]
    return publications, storage, snap, packet


def context(build_path, archive, artifact_path, items):
    build, run = inputs(build_path, archive)
    for item in items:
        abi = (archive / f"{item.slot}.abi").read_bytes()
        check(
            sha256(abi).hexdigest() == PREIMAGES[item.slot] and abi == item.abi,
            "observation preimage",
        )
    runtime = run["runtime"]["R20Medium"]
    artifact, init, deployed = proofs.receiver(artifact_path, CONTROLLER, runtime)
    contracts = {
        "archive": {"address": CONTROLLER, "codeHash": runtime},
        "receiver": {"address": receiver.APPLICATION, "codeHash": hx(keccak(deployed))},
    }
    result = {
        **proofs.trusted_projection(),
        "run": RUN,
        "build": BUILD,
        "modules": build["modules"],
        "reproduced": len(run["receipts"]),
        "receiverArtifact": proofs.RECEIVER,
        "contracts": contracts,
        "observations": [o.summary() for o in items],
        "branches": {},
    }
    return result, build, run, artifact, init, deployed


def exercise(build_path, archive, artifact_path, items):
    result, build, run, artifact, init, deployed = context(
        build_path, archive, artifact_path, items
    )
    contracts = result["contracts"]
    witnesses = {}
    with chain(timestamp=START // 1000) as rpc:
        publications, storage, prior, packet = replay(rpc, build, run, archive, items)
        result["publications"] = publications
        baseline = rpc("evm_snapshot")
        for i, label in enumerate(("first", "second", "atomic")):
            if i:
                check(rpc("evm_revert", baseline if i == 1 else prior), "restore")
            atomic = i == 2
            current(rpc, items, 1 if atomic else 2)
            installation = receiver.deploy(rpc, init, deployed)
            item = items[int(i > 0)]
            other = items[int(i == 0)]
            if atomic:
                second = evidence.quantity(publications[1]["block"]["timestamp"])
                if (
                    evidence.quantity(
                        rpc("eth_getBlockByNumber", "latest", False)["timestamp"]
                    )
                    < second
                ):
                    advance_time(rpc, second)
                request = receiver.requests(artifact, item, other, packet)[1][1]
                witnesses["unspent"], result["unspent"] = receiver.late(
                    rpc, contracts, request
                )
                current(rpc, items, 1)
            witness, summary = receiver.exercise(
                rpc,
                contracts,
                artifact,
                item,
                other,
                storage,
                packet if atomic else None,
            )
            current(rpc, items, 2)
            result["branches"][label] = {"deployment": installation, **summary}
            witnesses[label] = witness
    return result, witnesses
