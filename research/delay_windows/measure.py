"""Slots, not polling times. The archive has no gateway or destination timestamps."""

from collections import Counter, defaultdict

from .archive import FIRST_DAY, ZERO, check
from .policies import candidates


def thresholds(row, current, slot, max_age):
    age = slot - row["slot"]
    since_support = slot - row["supportSlot"]
    epochs = current["epoch"] - row["epoch"]
    lag = current["slot"] - row["slot"]
    failed = [name for name, val, maximum in (
        ("selection-age", age, max_age), ("durable-epochs", epochs, 3),
        ("durable-time", lag, 24), ("support-age", since_support, 3),
    ) if not 0 <= val <= maximum]
    return dict(slot=slot, currentEpoch=current["epoch"], currentSlot=current["slot"],
                observedAt=current["seenAtSlot"], ageSlots=age, sinceSupport=since_support,
                lagEpochs=epochs, lagSlots=lag, failed=failed)


def timeline(history):
    observed = {r["seenAtSlot"]:r for r in history.records.values()}
    blocks = {r["slot"]:r["height"] for r in history.rows.values()}
    current = None
    height = 0
    samples = {}
    for slot in range(1, history.end + 1):
        current = observed.get(slot, current)
        height = blocks.get(slot, height)
        samples[slot] = dict(slot=slot, block=blocks.get(slot), asOfHeight=height,
                             event="finalized" if slot in observed else "quiet",
                             currentEpoch=current["epoch"] if current else None)
    return samples


def measure(history, policy, samples, max_age=51):
    rows = candidates(history, policy)
    lookup = {r["epoch"]:r for r in rows}
    by_epoch = history.records
    ready = defaultdict(list)
    decisions = defaultdict(list)
    for row in rows:
        if row["decisionSlot"] is not None:
            decisions[row["decisionSlot"]].append(row)
        if row["result"] == "eligible":
            ready[row["supportSlot"]].append(row)

    # Only earlier successful handovers grant access to another day. Distinct
    # screen walks prevent a rejected link from authorizing a later day.
    chains = {key:{FIRST_DAY} for key in ("atH", "modelHPlus2")}
    latest = None
    result = Counter()
    age_max = lag_max = longest_gap = dry = 0
    for slot, sample in samples.items():
        current = by_epoch.get(sample["currentEpoch"])
        available = ready.get(slot, [])
        for key, offset in (("atH", 0), ("modelHPlus2", 2)):
            for row in ready.get(slot-offset, []):
                point = thresholds(row, current, slot, max_age)
                point.update(asOfHeight=sample["asOfHeight"], block=sample["block"])
                if row["day"] not in chains[key]:
                    point["failed"].append("prior-day-not-reachable")
                if not point["failed"] and history.rows[row["height"]]["next"] != ZERO:
                    chains[key].add(row["day"] + 1)
                row[key] = point
        if available:
            latest = max(available, key=lambda row:row["epoch"])
        view = dict(new=[r["epoch"] for r in available], latest=latest["epoch"] if latest else None)
        view["decisions"] = {r["epoch"]: r["result"] for r in decisions.get(slot, [])}
        if latest:
            timing = thresholds(latest, current, slot, max_age)
            if latest["day"] not in chains["atH"]:
                timing["failed"].append("prior-day-not-reachable")
            view.update({k:timing[k] for k in ("ageSlots","sinceSupport","lagEpochs","lagSlots","failed")})
            age_max = max(age_max, timing["ageSlots"])
            lag_max = max(lag_max, timing["lagSlots"])
        if current:
            candidate = lookup[current["epoch"]]
            decision = candidate["decisionSlot"]
            view["durableStatus"] = (candidate["result"] if decision and slot >= decision else "pending-support")
        else:
            view["durableStatus"] = "no-native-record"
        if not current:
            status = "no-native-record"
        elif not latest:
            status = "no-supported-link"
        elif "prior-day-not-reachable" in view["failed"]:
            status = "prior-day-not-reachable"
        elif view["failed"]:
            status = "stale"
        else:
            status = "within-bounds"
        view["status"] = status
        dry = dry + 1 if latest and status != "within-bounds" else 0
        longest_gap = max(longest_gap, dry)
        result[status] += 1
        sample[policy] = view

    matching = [r for r in rows if r["result"] == "eligible"]
    for row in matching:
        row.setdefault("modelHPlus2", None)
    gaps = [b["supportSlot"]-a["supportSlot"] for a,b in zip(matching,matching[1:])]
    windows = {}
    for key in chains:
        observations = [r[key] for r in matching if r[key] is not None]
        windows[key] = dict(checked=len(observations), censored=len(matching)-len(observations),
                            passed=sum(not v["failed"] for v in observations),
                            failures=Counter(f for x in observations for f in x["failed"]),
                            daysReachable=sorted(chains[key]))
    return dict(records=rows, counts=Counter(r["result"] for r in rows),
                localCounts=Counter(r["local"] for r in rows), windows=windows,
                handovers=[dict(epoch=r["epoch"], day=r["authorizesDay"], support=r["supportSlot"])
                           for r in matching if "authorizesDay" in r],
                longestSupportGap=max(gaps, default=None),
                tailAfterLastSupport=history.end-latest["supportSlot"] if latest else None,
                selectedToSupportSlots=Counter(r["ageAtSupport"] for r in matching),
                durableLagSlotsAtSupport=Counter(r["atH"]["lagSlots"] for r in matching),
                late=sum(len(r["steps"]) == 2 for r in matching),
                maxAgeAtSupport=max((r["ageAtSupport"] for r in matching), default=None),
                maxAgeOfLatest=age_max if latest else None, maxLagOfLatest=lag_max if latest else None,
                longestStaleRun=longest_gap, slotCounts=result,
                durableSlotCounts=Counter(s[policy]["durableStatus"] for s in samples.values()))


def compare_receipt(history, decisions, receipt):
    check(receipt["bootstrap"] == "0x7a4b5870fdc0db1ec23b5963a2c555a4a08fc63696ade0499c7493b88a708014",
          "different delayed receipt bootstrap")
    updates = receipt["updates"]
    cases = {r["epoch"]:r for r in decisions["records"] if r["result"] == "eligible"}
    start = 0
    matched = {}
    for tx, read, repeat in zip(updates, receipt["observations"], receipt["repeats"], strict=True):
        e = tx["epoch"]
        check(e in cases and e not in matched, f"receipt E{e} not independently eligible or repeated")
        r = cases[e]
        selected = history.rows[r["height"]]
        check(tx["action"] == "advance" and tx["start"] == start and tx["end"] == r["height"] > start
              and tx["state"] == selected["stateCommitment"] and tx["size"] == tx["proofBytes"]+68,
              f"receipt E{e} selection mismatch")
        for key in ("root", "parent", "target", "targetEpoch", "support", "supportSlot", "supportEpoch", "weight"):
            check(tx[key] == r[key], f"receipt E{e} mismatched {key}")
        check(read["status"] == "verified" and read["epoch"] == e and read["height"] == r["height"]
              and read["root"] == r["root"] and read["nativeMs"] == selected["timeMs"]
              and read["slot"] == r["slot"] and read["stateCommitment"] == tx["state"]
              and read["recordSha256"] == history.records[e]["recordSha256"], f"different observed record E{e}")
        check(repeat["action"] == "duplicate" and tx["calldata"] == repeat["calldata"]
              and repeat["size"] == tx["size"] and repeat["nonzero"] == tx["nonzero"]
              and repeat["block"] == read["destinationHash"] and repeat["number"] == read["destinationBlock"],
              f"different duplicate receipt E{e}")
        matched[e] = dict(gas=tx["gas"], calldataBytes=tx["size"], proofBytes=tx["proofBytes"],
                          repeatGas=repeat["gas"], supportSlots=r["ageAtSupport"], frames=r["frames"],
                          sender=tx["sender"])
        start = r["height"]
    check(matched, "no receipts")
    return dict(matched=matched, missingWithinSample=[e for e in cases if min(matched)<=e<=max(matched)
                                                     and e not in matched],
                totalAdvanceGas=sum(r["gas"] for r in matched.values()),
                totalCalldataBytes=sum(r["calldataBytes"] for r in matched.values()),
                outsideSample=[e for e in cases if e<min(matched) or e>max(matched)])
