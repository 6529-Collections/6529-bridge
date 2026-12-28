"""Independent necessary conditions on trusted native rows. Never verifies an EVM link."""

from .archive import FIRST_DAY, ZERO, check

V1 = "v1"
DELAYED = "delayed"


def enough(weight, roster):
    return 0 <= weight <= roster["x"] and 3 * weight > max(2 * roster["x"], roster["w"] - roster["f"])


def announcement(row):
    day_index = row["slot"] // 2880
    if row["slot"] % 2880 < 2640:
        return row["next"] == ZERO and row["effective"] == 0
    return row["next"] != ZERO and row["effective"] == (day_index+1)*2880


def missing(history, epoch):
    return "end-of-prefix" if history.end < epoch * 8 else "missing-epoch"


def candidates(history, policy):
    check(policy in (V1, DELAYED), "unknown policy")
    authorized = {FIRST_DAY: history.rosters[FIRST_DAY]["root"]}
    decisions = []
    for e, rec in history.records.items():
        selected = history.rows[rec["height"]]
        day = selected["day"]
        row = dict(epoch=e, slot=rec["slot"], blockEpoch=selected["epoch"], height=rec["height"],
                   root=rec["root"], day=day, seenAtHeight=rec["seenAtHeight"], seenAtSlot=rec["seenAtSlot"],
                   decisionSlot=rec["seenAtSlot"], dayReachable=authorized.get(day) == history.rosters[day]["root"], steps=[])
        row["local"] = assess(history, policy, row)
        if row["local"] == "end-of-prefix":
            row["decisionSlot"] = None
        if not row["dayReachable"]:
            row["result"] = "prior-day-not-reachable"
            row["decisionSlot"] = rec["seenAtSlot"]
        else:
            row["result"] = row["local"]
        if row["result"] == "eligible" and selected["next"] != ZERO:
            if day + 1 not in authorized:
                authorized[day + 1] = selected["next"]
                row["authorizesDay"] = day + 1
            elif authorized[day + 1] != selected["next"]:
                row["result"] = "conflicting-authorization"
        decisions.append(row)
    return decisions


def assess(history, policy, out):
    e, rows = out["epoch"], history.rows
    selected = rows[out["height"]]
    day = selected["day"]
    roster = history.rosters[day]
    if e < 2 or selected["slot"] != 8*e:
        return "skipped-selected-start"
    t = e+2 if policy == V1 else out["seenAtSlot"] // 8
    out["targetEpoch"] = t
    if t < e+2 or t > e+4:
        return "outside-realization-range"
    target = history.first.get(t)
    if not target:
        return missing(history, t)
    if target["slot"] != 8*t:
        return "skipped-target-start"
    if target["day"] != day:
        return "cross-day-target"
    p = rows[target["height"]-1]
    out.update(target=target["height"], parent=p["height"], sourceEpoch=target["justifiedEpoch"])
    if p["epoch"] != t-1 or p["day"] != day:
        return "missing-parent-epoch"
    if policy == V1 and (p["justifiedEpoch"] != e or p["justifiedRoot"] != selected["root"] or not p["bits"] & 1):
        return "missing-source-justification"
    if (out["seenAtHeight"] != target["height"] or p["finalizedEpoch"] >= e
            or target["finalizedEpoch"] != e or target["finalizedRoot"] != selected["root"]):
        return "other-finalization-step"
    if policy == V1:
        if not all(enough(p[key], roster) for key in ("prevTargetWeight", "currTargetWeight")):
            return "insufficient-parent-weight"
        if target["currTargetWeight"] != 0 or target["justifiedEpoch"] != t-1:
            return "unsupported-target-start"
    successor = selected["next"]
    if successor != ZERO and policy == V1 and day+1 not in history.rosters:
        return "missing-successor-roster"
    if successor != ZERO and day+1 in history.rosters and history.rosters[day+1]["root"] != successor:
        return "different-successor"
    if not announcement(selected) or not announcement(p) or successor != ZERO and p["next"] != successor:
        return "invalid-announcement"
    for step in ((1,) if policy == V1 else (1, 2)):
        end = history.first.get(t+step)
        if end is None:
            out["decisionSlot"] = next((b["slot"] for n, b in history.first.items() if n > t+step), None)
            return "missing-epoch" if out["decisionSlot"] else "end-of-prefix"
        out["decisionSlot"] = end["slot"]
        if policy == V1 and end["slot"] != 8*(t+step):
            return "skipped-terminal-start"
        if policy == DELAYED and end["day"] != day:
            return "cross-day-support"
        before = rows[end["height"]-1]
        if before["epoch"] != t+step-1:
            return "missing-support-epoch"
        weight = before["currTargetWeight" if step == 1 else "prevTargetWeight"]
        out["steps"].append(dict(epoch=t+step, slot=end["slot"], height=end["height"], weight=weight))
        if enough(weight, roster):
            break
    else:
        return "insufficient-target-weight"
    if not end["bits"] & step:
        return "no-justification-bit"
    if policy == V1:
        if end["justifiedEpoch"] != t or end["justifiedRoot"] != target["root"]:
            return "missing-terminal-justification"
        if end["finalizedEpoch"] != t-1 or end["finalizedRoot"] != target["justifiedRoot"]:
            return "other-terminal-step"
    suffix = [rows[i] for i in range(target["height"], end["height"]+1)]
    if not 2 <= len(suffix) <= (9 if policy == V1 else 17):
        return "unsupported-suffix"
    # Recount the native first-inclusion weights for T. Votes arriving in H
    # are intentionally excluded because its transition has already run.
    credited = 0
    seen = set()
    for block in suffix:
        if not announcement(block) or (successor != ZERO and block["day"] == day and block["next"] != successor):
            return "different-announcement"
        if policy == V1 and any(v["slot"] // 8 != t - int(block is target) for v in block["votes"]):
            return "unsupported-vote-timing"
        if block is end:
            break
        for first in block["first"]:
            if first["slot"] // 8 != t:
                continue
            key = first["index"]
            member = roster["entries"][key]
            check(key not in seen and member["keyId"] == first["keyId"], "different native first inclusion")
            seen.add(key)
            if member["active"] and not member["first"]:
                credited += first["w"]
    check(weight == credited, "different native credit")
    out.update(support=end["height"], supportEpoch=t+step, supportSlot=end["slot"], weight=weight,
               frames=len(suffix), missedSlots=end["slot"]-target["slot"]+1-len(suffix),
               ageAtSupport=end["slot"]-selected["slot"], waitFromRealization=end["slot"]-target["slot"],
               immediatelySuperseded=end["justifiedEpoch"] != t)
    return "eligible"
