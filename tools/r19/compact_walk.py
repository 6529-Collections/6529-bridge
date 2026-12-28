"""Plan a compact walk using one offline vote export and its matching openings.

The input records describe what the source observed. This tool checks which
links the current Builder can prepare and which roster transitions connect
them. It cannot authenticate the source, establish finality or predict a
successful destination receipt. Independently pin the anchor and verify the
payloads with CompactLink before treating any result as accepted.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from typing import NamedTuple

from reader.codec import check, num, u, uint
from . import native_relay as wire
from .compact import Builder, hx, justified, proofkeys, read
from .sepolia import raw

FIRST = wire.FIRST_DAY
EPOCH = 8
DEFAULT_MS = wire.DEFAULT_SLOT_MS
STOCK_MS = wire.STOCK_SLOT_MS


class Clock(NamedTuple):
    slots: int
    fix: int

    @property
    def epochs(self):
        return self.slots // EPOCH

    def announced(self, epoch):
        return epoch % self.epochs >= self.fix // EPOCH

    def handover(self, epoch):
        # The selected record must carry the next roster. T = E + 2 must
        # still use the old one, even if H = T + 1 crosses the boundary.
        return self.announced(epoch) and epoch % self.epochs <= self.epochs - 3


def clock(slot_ms):
    return Clock(wire.slots_per_day(slot_ms), wire.FIX_MS // slot_ms)


def roster_summary(roster):
    return dict(day=roster["day"], root=roster["root"], entries=len(roster["entries"]),
                total=roster["w"], active=roster["x"], first=roster["f"],
                minimum=max(2 * roster["x"], roster["w"] - roster["f"]) // 3 + 1)


def membership(old, new):
    def keys(day):
        return {r["keyId"]: (r["weight"], r["active"]) for r in day["entries"]}
    before, after = keys(old), keys(new)
    return dict(before=roster_summary(old), after=roster_summary(new),
                removed=[dict(keyId=k, weight=before[k][0], active=before[k][1]) for k in sorted(before.keys() - after)],
                added=sorted(after.keys() - before),
                reweighted=sum(before[k][0] != after[k][0] for k in before.keys() & after.keys()))


def index_export(b):
    timing = clock(b.slot_ms)
    meta = read(b.data / "summary.json")
    other = read(b.material / "summary.json")
    for field in ("network", "genesis", "head", "height", "slot", "scheduleRoot", "finalizedEpoch",
                  "finalizedHeight", "finalizedRoot"):
        check(meta[field] == other[field], f"openings differ from export at {field}")
    check(meta["genesis"] == b.profile["anchorRoot"] and meta["network"] == b.profile["network"]
          and meta["scheduleRoot"] == b.profile["scheduleRoot"] == hx(b.start[4][-1]), "wrong source profile")
    check(len(b.records) == meta["observedRecords"] and b.records, "missing or duplicate source records")
    check(0 < uint(meta["height"]) <= uint(meta["slot"]) < len(b.start[4]) * timing.slots, "unsupported source range")
    history = sha256()
    first, exact = {}, {}
    last, root = 0, meta["genesis"]
    for height in range(1, meta["height"] + 1):
        row = b.row(height)
        slot = uint(row["slot"])
        check(last < slot and row["parent"] == root and row["network"] == meta["network"], "broken exported branch")
        check(row["epoch"] == slot // EPOCH and row["day"] == FIRST + slot // timing.slots
              and row["rule"] == 1 + slot // timing.slots
              and row["timeMs"] == FIRST * wire.DAY_MS + slot * b.slot_ms, "different native clock")
        signed = raw(row["raw"])
        check(signed, "empty signed block")
        history.update(u(len(signed)))
        history.update(signed)
        first.setdefault(row["epoch"], row)
        if slot % EPOCH == 0:
            exact[row["epoch"]] = row
        last, root = slot, row["root"]
    check(last == meta["slot"] and root == meta["head"], "different export tip")
    for e, r in b.records.items():
        check(0 < uint(r["height"]) < uint(r["seenAtHeight"]) <= meta["height"], "invalid record heights")
        block, seen = b.row(r["height"]), b.row(r["seenAtHeight"])
        check(r["slot"] == block["slot"] and r["root"] == block["root"] and r["seenAtSlot"] == seen["slot"]
              and seen["finalizedEpoch"] == e and seen["finalizedRoot"] == r["root"], "different native observation")
    return dict(meta, historySha256=history.hexdigest()), first, exact


def refusal(b, record, first, exact):
    """Classify missing boundaries before requesting files that cannot exist."""
    e = record["epoch"]
    t = e + 2
    if e < 2 or record["slot"] != EPOCH * e:
        return "skipped-selected-start"
    if t not in exact:
        return "skipped-target-start"
    target = exact[t]
    if target["day"] != b.row(record["height"])["day"]:
        return "crossed-roster-day"
    parent = b.row(target["height"] - 1)
    if (parent["epoch"] != t - 1 or parent["justifiedEpoch"] != e
            or parent["justifiedRoot"] != record["root"] or not parent["bits"] & 1):
        return "missing-source-justification"
    if record["seenAtHeight"] != target["height"]:
        return "other-finalization-step"
    if target["day"] not in b.lists:
        return "missing-roster"
    roster = b.lists[target["day"]]
    if not all(justified(parent[k], roster) for k in ("prevTargetWeight", "currTargetWeight")):
        return "insufficient-parent-weight"
    if target["currTargetWeight"] or target["justifiedEpoch"] != t - 1:
        return "unsupported-target-start"
    if t + 1 not in first:
        return "missing-terminal-epoch"
    if t + 1 not in exact:
        return "skipped-terminal-start"
    terminal = exact[t + 1]
    timing = clock(b.slot_ms)
    if terminal["day"] not in b.lists or (timing.handover(e) and target["day"] + 1 not in b.lists):
        return "missing-successor-roster"
    if not justified(b.row(terminal["height"] - 1)["currTargetWeight"], roster):
        return "insufficient-target-weight"
    if terminal["justifiedEpoch"] != t or terminal["justifiedRoot"] != target["root"]:
        return "missing-terminal-justification"
    if terminal["finalizedEpoch"] != t - 1 or terminal["finalizedRoot"] != target["justifiedRoot"]:
        return "other-terminal-step"
    return None


def prior_days(t, proofs, slot_ms=DEFAULT_MS):
    """Roster lists needed by positive participation openings in _installWindow."""
    needed = set()
    timing = clock(slot_ms)
    for key, proof in zip(proofkeys(t, slot_ms=slot_ms)[7:], proofs[9:], strict=True):
        # StateProof v1 then tree header, length-prefixed key and optional value.
        key = raw(key)
        pos = 458 + 45 + len(key)
        check(proof[:6] == bytes.fromhex("411400010001") and len(proof) > pos
              and num(proof[499:503]) == len(key) and proof[503:pos] == key
              and proof[pos] in (0, 1), "invalid participation opening")
        if proof[pos]:
            needed.add(FIRST + num(key[2:]) // timing.epochs)
    return sorted(needed)


def candidate(b, record, exact):
    """Build in isolation. A new roster is only usable via a separate anchored walk."""
    e = record["epoch"]
    t = e + 2
    target, terminal = exact[t], exact[t + 1]
    day = target["day"]
    timing = clock(b.slot_ms)
    selected, parent, _, _, _, proofs, suffix = b.link(0, e, set())
    fields = selected[1]
    check(fields[11] == parent[1][11] == suffix[0][1][11] == raw(b.lists[day]["root"])
          and suffix[-1][1][11] == raw(b.lists[terminal["day"]]["root"]),
          "exported roster differs")
    if timing.handover(e):
        announced = raw(b.lists[day + 1]["root"])
        effective = (day + 1 - FIRST) * timing.slots
        check(announced != bytes(32) and all(s[12] == announced and s[13] == effective
                                            for s in (fields, parent[1], suffix[0][1])),
              "inconsistent roster announcement")
    else:
        check(fields[12] == bytes(32) and fields[13] == 0, "unexpected roster announcement")
    return dict(epoch=e, day=day, height=record["height"], slot=record["slot"], root=record["root"],
                targetHeight=target["height"], terminalHeight=terminal["height"],
                credited=b.row(terminal["height"] - 1)["currTargetWeight"],
                minimum=roster_summary(b.lists[day])["minimum"], priorDays=prior_days(t, proofs, b.slot_ms))


def screen(b, first, exact):
    eligible, refused = {}, {}
    for e, record in sorted(b.records.items()):
        why = refusal(b, record, first, exact)
        if why:
            refused[e] = why
            continue
        try:
            eligible[e] = candidate(b, record, exact)
        except FileNotFoundError:
            refused[e] = "missing-opening"
        except KeyError as exc:
            if not str(exc.args[0]).startswith("0x"):
                raise
            refused[e] = "missing-opening-key"
        except ValueError as exc:
            refused[e] = f"builder: {exc}"
    return eligible, refused


def seam(b, day, first, refused):
    """Describe the first new-day block and what was visible on this branch."""
    timing = clock(b.slot_ms)
    slot = (day - FIRST) * timing.slots
    fix = slot - timing.slots + timing.fix
    needed = fix // EPOCH
    incoming = next(row for e, row in sorted(first.items()) if e >= slot // EPOCH)
    visible = b.records.get(incoming["finalizedEpoch"])
    announcement = None
    # A commitment in an ordinary block is not authorization. Show its
    # first appearance separately from the source's finality observation.
    for height in range(incoming["height"] - 1, 0, -1):
        row = b.row(height)
        if row["slot"] < fix:
            break
        fields = wire.state(row["state"])
        if fields[12] != bytes(32) and fields[13] == slot:
            announcement = dict(height=height, slot=row["slot"], root=hx(fields[12]))
    first_next = next((r for _, r in sorted(b.records.items())
                       if fix <= r["slot"] < slot and r["seenAtHeight"] >= incoming["height"]), None)
    detail = {}
    if b.slot_ms == STOCK_MS:
        # Any actual, observed checkpoint in this interval could have
        # provided authority. Report all missed options at a blocked seam.
        detail["attempts"] = [dict(epoch=e, reason=refused.get(e, "missing-native-record"))
                              for e in range(needed, slot // EPOCH - 2)]
    return dict(day=day, slot=slot, firstHeight=incoming["height"], firstSlot=incoming["slot"],
                neededEpoch=needed, reason=refused.get(needed, "missing-native-record"),
                observedEpoch=incoming["finalizedEpoch"], observedSlot=visible["slot"] if visible else None,
                announcement=announcement, laterObservation=first_next, **detail)


def select(anchor, through, eligible, sparse, slot_ms=DEFAULT_MS):
    """Allow sparse ancestry within one authorized day. Never skip a day change."""
    timing = clock(slot_ms)
    authorized = set(anchor["days"])
    installed, path, excluded, transitions = set(), [], {}, {}
    candidates = [e for e in sorted(eligible) if anchor["epoch"] < e <= through]
    for e in candidates:
        item = eligible[e]
        day = item["day"]
        if day not in authorized:
            break
        if not set(item["priorDays"]).issubset(installed | {day}):
            excluded[e] = "prior-roster-not-installed"
            continue
        installed.add(day)
        path.append(e)
        if timing.handover(e):
            transitions.setdefault(day, e)
            authorized.add(day + 1)
            if (e + 3) % timing.epochs == 0:
                installed.add(day + 1)
    if sparse and path:
        # Keep the first usable transition for each earlier day. The last
        # requested/reachable link already covers its own day. If a supplied
        # anchor authorizes two days, retaining the old-day link can also
        # supply a prior list required by the new day's proposer window.
        last = path[-1]
        path = [e for d, e in transitions.items() if d < eligible[last]["day"]] + [last]
    return path, authorized, excluded


def report(b, anchor_height=0, through=None, sparse=False):
    timing = clock(b.slot_ms)
    meta, first, exact = index_export(b)
    uint(anchor_height)
    check(anchor_height <= meta["height"], "anchor outside source")
    if anchor_height:
        row = b.row(anchor_height)
        check(row["slot"] % EPOCH == 0 and b.records.get(row["epoch"], {}).get("height") == anchor_height,
              "anchor must be a recorded epoch start")
    initial = b.anchor(anchor_height)[1]
    day, epoch = FIRST + initial[4] // timing.epochs, initial[4]
    check(initial[11] == raw(b.lists[day]["root"]), "wrong anchor roster")
    days = [day]
    check((initial[12] != bytes(32)) == timing.announced(epoch)
          and (initial[12] != bytes(32) or initial[13] == 0), "wrong anchor announcement")
    if initial[12] != bytes(32):
        check(initial[13] == (day + 1 - FIRST) * timing.slots and day + 1 in b.lists
              and initial[12] == raw(b.lists[day + 1]["root"]), "wrong anchor successor")
        days.append(day + 1)
    anchor = dict(height=anchor_height, root=b.row(anchor_height)["root"] if anchor_height else meta["genesis"],
                  epoch=epoch, days=days)
    stop = max(b.records) if through is None else uint(through)
    check(epoch < stop <= max(b.records), "target must follow the anchor and lie inside the observed records")
    eligible, refused = screen(b, first, exact)
    path, authorized, excluded = select(anchor, stop, eligible, sparse, b.slot_ms)
    last_day = FIRST + stop // timing.epochs if through is not None else FIRST + meta["slot"] // timing.slots
    blocked = next((d for d in range(day + 1, last_day + 1) if d not in authorized), None)
    steps, changes, changed = [], [], set()
    installed, old = set(), anchor_height
    for e in path:
        item = eligible[e]
        payload, end = b.make(old, [e], installed)
        check(end == item["height"] and end > old, "nonadvancing link")
        steps.append(dict(**item, start=old, proofBytes=len(payload), proofSha256=sha256(payload).hexdigest()))
        d = item["day"]
        if timing.handover(e) and d not in changed:
            changed.add(d)
            changes.append(dict(epoch=e, height=end, effectiveSlot=(d + 1 - FIRST) * timing.slots,
                                **membership(b.lists[d], b.lists[d + 1])))
        old = end
    reason = None
    if through is not None and through not in path:
        reason = refused.get(through) or excluded.get(through) or (
            "missing-native-record" if through not in b.records else "unreachable-roster")
    detail = dict(slotMs=b.slot_ms) if b.slot_ms == STOCK_MS else {}
    return dict(scope="Offline preparation only. Source pins and destination verification remain required.",
                source=b.profile["name"], network=meta["network"], head=meta["head"], anchor=anchor,
                startHash=hx(wire.pin(b.start)), historySha256=meta["historySha256"],
                latestRecordEpoch=max(b.records), latestRecordRefusal=refused.get(max(b.records)),
                records=len(b.records), eligible=len(eligible), eligibleEpochs=list(eligible),
                refused=len(refused), reasons=dict(Counter(refused.values())), refusals=refused,
                missingRecords=[e for e in range(2, max(b.records) + 1) if e not in b.records],
                firstUnsupported=seam(b, blocked, first, refused | excluded) if blocked else None,
                excludedFromAnchor=excluded, mode="sparse" if sparse else "all", through=through, targetRefusal=reason,
                epochs=path, stepCount=len(steps), handoverCount=len(changes),
                endHeight=old, endEpoch=path[-1] if path else epoch,
                endRoot=steps[-1]["root"] if steps else anchor["root"], handovers=changes, steps=steps, **detail)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("openings", type=Path)
    parser.add_argument("--slot-ms", type=int, default=DEFAULT_MS, choices=wire.SLOT_MS,
                        help="Native milliseconds per slot, explicitly select 30000 for the stock clock")
    parser.add_argument("--anchor-height", type=int, default=0, help="Explicit externally checked start, zero for genesis")
    parser.add_argument("--through", type=int, help="Requested last checkpoint epoch, including any refusal")
    parser.add_argument("--sparse", action="store_true", help="Keep each required handover and the last reachable link")
    parser.add_argument("--output", type=Path, help="Write the complete JSON report to a fresh file")
    args = parser.parse_args()
    builder = Builder(args.export, args.openings, slot_ms=args.slot_ms)
    result = report(builder, args.anchor_height, args.through, args.sparse)
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
        result = {key: value for key, value in result.items()
                  if key not in {"steps", "refusals", "eligibleEpochs", "handovers", "epochs"}}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
