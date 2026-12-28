"""Cold restart on a sealed 256-member trace, with an explicitly trusted local RPC."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.model import START
from research.r20_large_meter.evidence import reconstruct
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import STATE, hx, raw

from .archive import CONTROLLER, RUN, archive, payload, policy
from .host import mine, overlap_masks, prepare_offer, publication, snapshot, start
from .relay import controls, recover, sdk_files


def save(work, name, item):
    data = (json.dumps(item, sort_keys=True, indent=2) + "\n").encode()
    with (work / name).open("xb") as target:
        target.write(data)
    return sha256(data).hexdigest()


def simulate(rpc, actor, data, refused=None):
    args = {
        "to": CONTROLLER,
        "from": actor,
        "value": "0x0",
        "gas": hex(16000000),
        "data": hx(data),
    }
    if refused:
        return rpc(
            "eth_call", args, "latest", expected_error=hx(keccak(refused.encode())[:4])
        )
    return raw(rpc("eth_call", args, "latest"))


def receipt(rec):
    return {
        "sender": rec["from"],
        "tx": rec["transactionHash"],
        "blockHash": rec["blockHash"],
        "height": int(rec["blockNumber"], 16),
        "gas": int(rec["gasUsed"], 16),
        "status": int(rec["status"], 16),
    }


def trial(folder, sdk, work):
    run = archive(folder)
    pins = policy(folder, run)
    compiled = sdk_files(sdk)
    work.mkdir()
    with chain(timestamp=START // 1000) as rpc:
        prior = start(rpc, folder, run, pins)
        ref = rpc("eth_blockNumber")
        offer = prepare_offer(rpc, run, pins, ref)
        pre, finish, repeat, extra = run["receipts"][-4:]
        check(
            pre["seat"] == repeat["seat"] == 1
            and finish["seat"] == 2
            and pre["sender"] != finish["sender"],
            "replacement sender",
        )
        tag = offer["initial"]["tag"]
        (txid,) = rpc("eth_getBlockByNumber", ref, False)["transactions"]
        prepared = receipt(rpc("eth_getTransactionReceipt", txid))
        simulate(
            rpc,
            finish["sender"],
            raw(offer["preparation"]["data"]),
            "AlreadyInstalled()",
        )
        declined = controls(sdk, offer)
        offer["recheck"] = snapshot(rpc, pins, run, tag)
        check(
            offer["recheck"] == offer["initial"] and publication(rpc, pins)[2] == prior,
            "context changed",
        )
        sent = save(work, "offer.json", offer)
        candidate = recover(sdk, offer)
        # Only the independent observer now opens the expected continuation.
        check(
            candidate == payload(folder, finish) == payload(folder, repeat),
            "archive mismatch",
        )
        check(sdk_files(sdk) == compiled, "changed SDK")
        output = simulate(rpc, finish["sender"], candidate)
        check(hx(keccak(output)) == finish["returnHash"], "simulation")
        check(
            publication(rpc, pins)[2] == prior
            and snapshot(rpc, pins, run, tag) == offer["recheck"],
            "stale before submission",
        )
        completed = receipt(mine(rpc, finish, candidate))
        check(completed["status"] == 1, "unpublished")
        post = publication(rpc, pins)[2]
        selected = decode([STATE], post["latest"])[0]
        check(
            output == post["latest"]
            and hx(selected[1]) == pins["selectedRoot"]
            and selected[4] == 6064
            and selected[-1] == 29
            and post["end"] == 6087
            and hx(post["observation"]) == run["history"][-1]["observed"]
            and post["nextDay"] == prior["nextDay"]
            and post["tags"] == overlap_masks(run)
            and post["tags"] != prior["tags"],
            "publication mismatch",
        )
        new = snapshot(rpc, pins, run, tag)
        check(
            new["acceptedRoot"] == pins["selectedRoot"]
            and new["prepared"]
            and new["ethereumBlock"] == completed["blockHash"],
            "partial acceptance",
        )
        declined["stale"] = recover(sdk, dict(offer, recheck=new), True)
        declined["alreadyPublished"] = recover(
            sdk, dict(offer, initial=new, recheck=new), True
        )
        simulate(rpc, repeat["sender"], candidate, "BadSequence()")
        duplicate = receipt(mine(rpc, repeat, candidate))
        check(
            duplicate["status"] == 0 and publication(rpc, pins)[2] == post,
            "replayed delivery",
        )
        final = receipt(mine(rpc, extra, payload(folder, extra)))
        check(final["status"] == 0 and publication(rpc, pins)[2] == post, "later reuse")
        client = rpc("web3_clientVersion")
    frames = [(r, payload(folder, r)) for r in run["receipts"]]
    trace = reconstruct("split", run, frames)
    proof = trace["windows"][-1]
    check(
        proof["tag"] == tag
        and proof["scope"] == offer["preparation"]["event"]["topics"][1]
        and trace["selected"] == new["acceptedRoot"],
        "verified history",
    )
    return {
        "archive": RUN,
        "client": client,
        "chainId": 31337,
        "controller": pins["controller"],
        "sdk": compiled,
        "offerSha256": sent,
        "calls": len(frames),
        "publishedWindows": len(trace["windows"]),
        "bootstrap": trace["bootstrap"],
        "trustedLocalRpc": True,
        "beforePublication": hx(keccak(prior["latest"])),
        "afterPublication": hx(keccak(post["latest"])),
        "observationBefore": hx(prior["observation"]),
        "observationAfter": hx(post["observation"]),
        "overlapBefore": prior["tags"],
        "overlapAfter": post["tags"],
        "initial": offer["initial"],
        "prepared": prepared,
        "completed": completed,
        "post": new,
        "duplicate": duplicate,
        "refusedReuse": final,
        "refusedOffers": declined,
        "repeatPrepare": "AlreadyInstalled()",
        "repeatAdvance": "BadSequence()",
        "advanceBytes": len(candidate),
        "advanceKeccak": hx(keccak(candidate)),
        "advanceSha256": sha256(candidate).hexdigest(),
        "window": proof,
    }


def main():
    args = argparse.ArgumentParser(description=__doc__)
    for key in ("archive", "sdk", "work"):
        args.add_argument(key, type=Path)
    a = args.parse_args()
    result = trial(a.archive.resolve(), a.sdk.resolve(), a.work)
    print("result.json SHA-256", save(a.work, "result.json", result))


if __name__ == "__main__":
    main()
