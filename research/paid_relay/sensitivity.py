"""Replay published job timings and price mined relay attempts. No new proof or bids."""
import json

from research.indexed.compile_lab import check, verified
from research.indexed.state_machine import SLOT
from .bonded import ACCOUNT_BOUNTY, BOND, RESULT_BOUNTY
from .earlier21 import SERVICE, SUPPORT
from .emissions import BPS, HOURLY_USD_E6, day_issuance, scenario
from .lifetime import measured, profiles
from .native_market import DAY, PERIOD
from .proving_cost import JOBS, JOBS_SHA
from .rolling import SERVICE_LIMIT
from .timing20 import validate
from .timing21 import REPEAT, REPEAT_SHA

ACCOUNT = 4844736 * 10**11
ABSENCE = 3814912 * 10**11  # Different wallets for the account and the absence.
SAME_WALLET_ABSENCE_TOTAL = 8470848 * 10**11
STORAGE = ACCOUNT + 3904640 * 10**11
RECEIPT = ACCOUNT + 4529536 * 10**11
SLOTS = range(321, 328)


def schedule():
    """Place four-thread jobs on two lanes. Start the serial tail after both lanes drain."""
    run = json.loads(verified(REPEAT, REPEAT_SHA))
    validate(run, returning=True)
    jobs = json.loads(verified(JOBS, JOBS_SHA))["jobs"]
    proof = verified(REPEAT.with_name("repeat304.bin"), run["proofSha256"])
    # Each duration includes the worker's local check. Queue and launch delays
    # between jobs are excluded. Preserve the recorded input and packing time.
    duration = {i: end - start for i, _, _, start, _, end in run["rows"]}
    done = {jobs[i]["label"]: 0 for i in run["hits"]}
    workers = [0, 0]
    groups = []
    for slot in SLOTS:
        names = {f"{kind}-{slot}" for kind in ("selector", "frame")}
        names.update(f"batch-{slot}-{i}" for i in range(33))
        names.update(f"sub-{slot}-{i}" for i in range(5))
        group = [i for i in duration if jobs[i]["label"] in names]
        check(len(group) == 40 and all(set(jobs[i]["children"]) <= names for i in group),
              "frame group depends on another slot")
        groups.append(group)

    def place(group, released):
        waiting = set(group)
        while waiting:
            # Prefer a longer ready job. Never start before its last dependency.
            candidates = []
            for i in waiting:
                children = jobs[i]["children"]
                if all(name in done for name in children):
                    ready = max([released] + [done[name] for name in children])
                    for lane, free in enumerate(workers):
                        candidates.append((max(ready, free), -duration[i], i, lane))
            check(candidates, "unsatisfied dependency")
            start, _, i, lane = min(candidates)
            workers[lane] = done[jobs[i]["label"]] = start + duration[i]
            waiting.remove(i)

    interval = SLOT * 10**6
    delays = []
    for offset, group in enumerate(groups):
        at = offset * interval
        place(group, at)
        delays.append(max(workers) - at)
    cutoff = len(groups) * interval
    remaining = [i for i in duration if jobs[i]["label"] not in done]
    tree = [i for i in remaining if i < 401]
    tail = sorted(i for i in remaining if i >= 401)
    check(len(tree) == 57 and len(tail) == 7, "unexpected job partition")
    place(tree, cutoff + run["inputUs"])
    elapsed = max(workers) - cutoff
    packing = run["update"]["readyElapsedUs"] - run["endUs"]
    check(packing >= 0, "packing clock")
    modeled = elapsed + sum(duration[i] for i in tail) + packing

    # Charge the entire host for every second, including idle gaps.
    def rent(us):
        return (HOURLY_USD_E6 * us + 3_600_000_000 - 1) // 3_600_000_000

    return dict(frameLatencyUs=delays, precomputeWorkerUs=sum(duration[i] for g in groups for i in g),
                treeAfter328Us=elapsed, serialUs=sum(duration[i] for i in tail),
                modeledReadyUs=modeled, modeledTotalUsdE6=rent(cutoff + modeled),
                beforeSelectionUsdE6=rent(cutoff), measuredTotalUsdE6=rent(run["update"]["readyElapsedUs"]),
                measuredReadyUs=run["update"]["readyElapsedUs"], proofBytes=len(proof),
                zeroBytes=proof.count(0), rawDataGas=40*len(proof) - 30*proof.count(0))


def quote(gas, seconds, wei, *, native_fee=STORAGE):
    """One winning update, including the native evidence fee once. Fixed 20% markup."""
    cost = scenario(0, gas=gas, seconds=seconds, gas_price_wei=wei, margin_bps=2000)
    return cost["requiredPerDelivery"] + (native_fee * 12 + 9) // 10


def first_opening(day, bps):
    blocks = (PERIOD - SERVICE + SUPPORT) // SLOT
    return min(SERVICE_LIMIT, day_issuance(day) * bps // BPS * blocks // (DAY // SLOT))


def economics():
    data, timing = measured()
    paid = profiles(data)[16][1]
    duplicate = data[16]["runs"]["returning"]["duplicateGas"]
    seconds = (timing["returning"] + 999999) // 1000000
    ceiling = first_opening(0, 10)
    contention = {}
    for landed in (1, 2, 3, 5):
        gas = paid + (landed - 1) * duplicate
        fixed = quote(gas, seconds, 0)
        slope = quote(gas, seconds, 1) - fixed
        limit = (ceiling - fixed) // slope
        check(quote(gas, seconds, limit) <= ceiling < quote(gas, seconds, limit + 1), "price ceiling")
        contention[landed] = dict(maxWei=limit, gas=gas,
                                  price=[quote(gas, seconds, g * 10**9) for g in (1, 5, 20)])
    shares = {}
    for day in (0, 365, 1461, 2922, 4383, 5844, 8766, 11688):
        shares[day] = [next((b for b in range(BPS + 1) if first_opening(day, b) >= price), None)
                       for price in contention[1]["price"][:2]]
    compute = scenario(0, gas=paid, seconds=seconds, gas_price_wei=0, margin_bps=0)["requiredPerDelivery"]
    costs = {}
    for wei in (10**8, 10**9, 5*10**9, 20*10**9, 50*10**9):
        def relay(gas):
            total = scenario(0, gas=gas, seconds=seconds, gas_price_wei=wei, margin_bps=0)
            return total["requiredPerDelivery"] - compute + STORAGE

        costs[wei] = dict(prover=compute, oneRelay=relay(paid), twoRelays=relay(paid + duplicate),
                          bondPpm=BOND * 10**6 // (compute + relay(paid)))
    cleanup = dict(account=ACCOUNT_BOUNTY - ACCOUNT, result=RESULT_BOUNTY - ABSENCE,
                   separate=ACCOUNT_BOUNTY + RESULT_BOUNTY - ACCOUNT - ABSENCE,
                   combined=ACCOUNT_BOUNTY + RESULT_BOUNTY - SAME_WALLET_ABSENCE_TOTAL)
    return dict(firstOpening=ceiling, mined=contention, minimumBps=shares, costs=costs, cleanup=cleanup)


if __name__ == "__main__":
    print(json.dumps(dict(timing=schedule(), funding=economics()), indent=2))
