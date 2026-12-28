"""Replay the sealed race, then recover through an independent local SDK process."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.model import START
from research.r20_frames import wire
from research.r20_large.transport import envelope
from research.r20_resume.__main__ import receipt, save, simulate
from research.r20_resume.archive import payload
from research.r20_resume.host import mine
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import STATE, hx

from .archive import BUILD, RUN, SUMMARY, policy
from .host import original, public_link, public_prepare, published, snapshot, storage
from .relay import controls, plan, sdk_files


def fresh(rpc, pin, run):
    preparation = public_prepare(rpc)
    initial = snapshot(rpc, pin, run, preparation)
    recheck = snapshot(rpc, pin, run, preparation)
    check(initial == recheck, "host moved before recovery")
    return {
        "pin": pin,
        "preparation": preparation,
        "initial": initial,
        "recheck": recheck,
    }


def expect_frontier(read, pin, latest, frontier):
    check(
        read["publishedRoot"] == pin[latest] and read["frontierRoot"] == pin[frontier],
        "unexpected state",
    )


def intervene(rpc, folder, pin, run, rows):
    first = receipt(original(rpc, folder, run, rows))
    public = public_prepare(rpc)
    before = snapshot(rpc, pin, run, public)
    expect_frontier(before, pin, "previousRoot", "frontierRoot")
    check(before["ethereumBlock"] == first["blockHash"], "before")
    # Reproduce the archived probes from separate lab actors. These bytes
    # never enter the replacement process.
    for n in range(119, 137):
        prior = storage(rpc)
        row = rows[n]
        result = mine(rpc, row, payload(folder, row))
        if n == 121:
            fix = receipt(result)
            published(rpc, run)
            after = snapshot(rpc, pin, run, public)
            expect_frontier(after, pin, "frontierRoot", "frontierRoot")
            check(
                fix["blockHash"] == after["ethereumBlock"]
                and after["progress"] == before["progress"],
                "wrong fix",
            )
        else:
            check(not row["accepted"] and storage(rpc) == prior, "refusal wrote state")
    return first, fix, before, after


def verify_tail(candidate, packet, pin):
    link, weights, memo, _, _ = public_link(packet, pin)
    projected = wire.remaining(link, 4)
    body = envelope(projected, weights, memo, 4, 7)
    check(
        candidate == keccak(b"advance(bytes)")[:4] + encode(["bytes"], [body]),
        "incompatible candidate",
    )
    return {
        "fullLinkHash": hx(projected[2]),
        "tailHash": hx(wire.tail(link, 4)),
        "memoHash": hx(keccak(memo)),
    }


def trial(folder, build, sdk, work):
    run, rows, pin = policy(folder, build)
    compiled = sdk_files(sdk)
    work.mkdir()
    with chain(timestamp=START // 1000) as rpc:
        pin["operator"] = rpc("eth_accounts")[2]
        first, fix, before, after = intervene(rpc, folder, pin, run, rows)
        # The replacement starts with only the selected context and public RPC data.
        offer = fresh(rpc, pin, run)
        current = offer["recheck"]
        expect_frontier(current, pin, "frontierRoot", "frontierRoot")
        check(current["blockNumber"] == 136, "unexpected restart point")
        nonce = int(rpc("eth_getTransactionCount", pin["operator"], "latest"), 16)
        stamp = save(work, "offer.json", offer)
        plan(sdk, {**offer, "initial": before, "recheck": before}, "need-ancestry")
        switched = plan(
            sdk, {**offer, "initial": before, "recheck": after}, "candidate"
        )
        rejected = controls(sdk, offer)
        check(offer == fresh(rpc, pin, run), "preflight observation")
        candidate = plan(sdk, offer, "candidate")
        # Compare the fresh offer to the race outcome only after reconstruction.
        check(
            candidate
            == switched
            == payload(folder, rows[137])
            == payload(folder, rows[138])
            and pin["operator"] == rows[137]["sender"],
            "archived continuation",
        )
        fingerprints = verify_tail(candidate, offer["preparation"], pin)
        output = simulate(rpc, pin["operator"], candidate)
        check(hx(keccak(output)) == rows[137]["returnHash"], "simulation")
        check(
            sdk_files(sdk) == compiled and offer == fresh(rpc, pin, run),
            "stale before submission",
        )
        accepted = receipt(mine(rpc, rows[137], candidate))
        check(
            accepted["status"] == 1
            and len({accepted["sender"], first["sender"], fix["sender"]}) == 3,
            "handover",
        )
        app, head, through, _ = published(rpc, run)
        check(
            app == head
            and app[4] == 6064
            and through == 6086
            and encode([STATE], [app]) == output,
            "advance did not publish",
        )
        done = storage(rpc)
        restart = fresh(rpc, pin, run)
        final = restart["recheck"]
        expect_frontier(final, pin, "selectedRoot", "selectedRoot")
        check(
            final["ethereumBlock"] == accepted["blockHash"]
            and before["progress"] == final["progress"],
            "published offer",
        )
        plan(sdk, {**offer, "recheck": final}, "suppressed", "already-published")
        plan(sdk, restart, "suppressed", "already-published")
        plan(sdk, {**restart, "recheck": current}, "rejected")
        check(
            rpc("eth_blockNumber") == hex(137) and done == storage(rpc),
            "unexpected second submission",
        )
        # The test host explicitly reproduces the earlier actor's refused request.
        simulate(rpc, first["sender"], candidate, "BadSequence()")
        duplicate = receipt(mine(rpc, rows[138], candidate))
        check(not duplicate["status"] and storage(rpc) == done, "replay changed state")
        plan(sdk, fresh(rpc, pin, run), "suppressed", "already-published")
        count = (
            int(rpc("eth_getTransactionCount", pin["operator"], "pending"), 16) - nonce
        )
        check(rpc("eth_blockNumber") == hex(138) and count == 1, "unexpected retry")
        client = rpc("web3_clientVersion")
    observations = {
        "run": RUN,
        "preparation": offer["preparation"],
        "before": before,
        "afterFix": after,
        "afterAdvance": final,
    }
    return {
        "trustedLocalHost": True,
        "chainId": 31337,
        "client": client,
        "run": RUN,
        "summary": SUMMARY,
        "build": BUILD,
        "sdk": compiled,
        "offerSha256": stamp,
        "observationsSha256": save(work, "observations.json", observations),
        "receipts": len(rows),
        "preparation": first,
        "competitor": fix,
        "completion": accepted,
        "forcedReplay": duplicate,
        "preFix": "need-ancestry",
        "changedPublication": "advance",
        "rejectedReads": rejected,
        "missingProgress": "suppressed",
        "afterAdvance": "already-published",
        "replacementSubmissions": count,
        "advanceBytes": len(candidate),
        "advanceSha256": sha256(candidate).hexdigest(),
        "advanceKeccak": hx(keccak(candidate)),
        **fingerprints,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("race", "build", "sdk", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    report = trial(
        args.race.resolve() / "race",
        args.build.resolve(),
        args.sdk.resolve(),
        args.output,
    )
    print("result.json SHA-256", save(args.output, "result.json", report))


if __name__ == "__main__":
    main()
