"""Reconcile native export, first participation and ordered local Ethereum events.

This diagnostic runs after native replay and EVM verification. It cannot verify
signatures, attest to Ethereum finality or turn a receipt file into an anchor.
The caller selects the clock independently of the 18-day profile and report.
"""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from . import native_relay as wire
from .daily_cost import hx
from .native_delivery import load
from .sepolia import raw


ZERO = hx(bytes(32))
EMPTY = (0, ZERO)


def minimum(day):
    """Smallest integer satisfying strict 6t > 2 max(2X, W - F)."""
    return max(2 * day["x"], day["w"] - day["f"]) // 3 + 1


def totals(day):
    keyed = {}
    w = x = f = 0
    for entry in day["entries"]:
        key = entry["keyId"]
        check(key not in keyed and not (entry["active"] and entry["first"]), "invalid list")
        keyed[key] = entry["weight"]
        w += entry["weight"]
        x += entry["weight"] if entry["active"] else 0
        f += entry["weight"] if entry["first"] else 0
    check((day["w"], day["x"], day["f"]) == (w, x, f), "wrong roster totals")
    return keyed


def day_at(epoch, *, slot_ms=wire.DEFAULT_SLOT_MS):
    return wire.FIRST_DAY + epoch // (wire.slots_per_day(slot_ms) // 8)


def check_slot(row, previous_slot, fields, *, slot_ms=wire.DEFAULT_SLOT_MS):
    """Check protocol time and the next roster's first slot, independent of block height."""
    slot = row["slot"]
    per_day = wire.slots_per_day(slot_ms)
    check(previous_slot < slot <= previous_slot + per_day and slot < 18 * per_day
          and row["timeMs"] == wire.FIRST_DAY * wire.DAY_MS + slot * slot_ms, "different source clock")
    if slot % per_day < wire.FIX_MS // slot_ms:
        check(fields[12] == bytes(32) and fields[13] == 0, "premature roster commitment")
    else:
        check(fields[12] != bytes(32) and fields[13] == (slot // per_day + 1) * per_day,
              "wrong handover slot")


@dataclass
class Finality:
    previous: tuple = EMPTY
    current: tuple = EMPTY
    finalized: tuple = EMPTY
    bits: int = 0
    prev_weight: int = 0
    curr_weight: int = 0

    def step(self, epoch, rosters, targets, *, slot_ms=wire.DEFAULT_SLOT_MS):
        """Run all four native masks in order on the old source checkpoints."""
        hits = []
        if epoch >= 2:
            old, recent = self.previous, self.current
            self.previous = recent
            self.bits = (self.bits << 1) & 15
            for candidate, tally, bit in ((epoch-1, self.prev_weight, 2), (epoch, self.curr_weight, 1)):
                if tally >= minimum(rosters[day_at(candidate, slot_ms=slot_ms)]):
                    self.bits |= bit
                    self.current = (candidate, targets[candidate]["root"])
            for index, (mask, point, distance) in enumerate(
                ((14, old, 3), (6, old, 2), (7, recent, 2), (3, recent, 1)), 1
            ):
                if self.bits & mask == mask and point[0] + distance == epoch:
                    self.finalized = point
                    hits.append(index)
        self.prev_weight, self.curr_weight = self.curr_weight, 0
        return hits

    def check_row(self, row):
        check(
            (self.bits, *self.previous, *self.current, *self.finalized, self.prev_weight, self.curr_weight)
            == tuple(row[k] for k in ("bits", "prevJustifiedEpoch", "prevJustifiedRoot", "justifiedEpoch",
                                      "justifiedRoot", "finalizedEpoch", "finalizedRoot", "prevTargetWeight",
                                      "currTargetWeight")), f"different native result at {row['height']}"
        )


def include(row, state, rosters, targets, seen, counters, *, slot_ms=wire.DEFAULT_SLOT_MS):
    """Use the vote day even when the including block is in a later day."""
    first, counts = [], []
    for vote in row["votes"]:
        epoch = vote["slot"] // 8
        roster = rosters[day_at(epoch, slot_ms=slot_ms)]
        current = row["epoch"] == epoch
        check(0 < vote["slot"] < row["slot"] and row["epoch"] - epoch in (0, 1)
              and epoch == vote["targetEpoch"] and vote["day"] == roster["day"]
              and vote["rosterRoot"] == roster["root"], "wrong vote context")
        counters["items"] += 1
        counters["crossDay"] += int(vote["day"] != row["day"])
        counters["delayed"] += int(row["slot"] > vote["slot"] + 1)
        source = state.current if current else state.previous
        correct = (epoch in targets and targets[epoch]["root"] == vote["targetRoot"] and
                   source == (vote["sourceEpoch"], vote["sourceRoot"]))
        indices = [i for i, n in zip(vote["committeeIndices"], vote["counts"], strict=True) if n]
        check(indices == vote["keyIndices"] and len(indices) > 0, "wrong signer indices")
        for index, key in zip(indices, vote["keyIds"], strict=True):
            check(0 <= index < len(roster["entries"]), "unknown signer index")
            entry = roster["entries"][index]
            check(key == entry["keyId"], "wrong signer")
            if key in seen[epoch]:
                counters["repeated"] += 1
                continue
            seen[epoch].add(key)
            weight = entry["weight"]
            first.append(dict(slot=vote["slot"], index=index, keyId=key, weight=weight, w=weight if correct else 0))
            counters["first"] += 1
            if not (correct and entry["active"] and weight):
                counters["firstWithoutCredit"] += 1
                continue
            counts.append(dict(target="Current" if current else "Previous", keyId=key, weight=weight))
            counters["credited"] += 1
            if current:
                state.curr_weight += weight
            else:
                state.prev_weight += weight
    check(row["first"] == first and row["counts"] == counts, f"different participation at {row['height']}")


def check_takeover(report, bills):
    switch = report["takeover"]
    h = report["handover"] + 1
    by_height = {b["first"]: b for b in bills if b["action"] == "relay"}
    check(h in by_height and switch["first"] == h, "missing replacement")
    tx = by_height[h]
    check(switch["primary"] != switch["alternate"] == tx["account"]
          and switch["dataHash"] == tx["dataHash"] and tx["tx"] == switch["accepted"]
          and switch["redeliveryRejected"] is True, "different replacement")
    for start, bill in by_height.items():
        expected = switch["primary"] if start < h else switch["alternate"]
        check(bill["account"] == expected, "unexpected sender")


def transition(day, roster, prior, point, row, *, slot_ms=wire.DEFAULT_SLOT_MS):
    weights = totals(roster)
    shared = weights.keys() & prior.keys()
    return dict(day=day, size=len(weights), introduced=sorted(weights.keys() - prior.keys()),
                removed=sorted(prior.keys() - weights.keys()),
                reweighted=sum(weights[k] != prior[k] for k in shared),
                authorizedAt=row["height"], authorizedSlot=row["slot"],
                effectiveSlot=(day-wire.FIRST_DAY)*wire.slots_per_day(slot_ms),
                oldHeight=point["height"], oldSlot=point["slot"], origin=point["root"],
                active=sum(e["active"] for e in roster["entries"]),
                w=roster["w"], x=roster["x"], f=roster["f"], minimum=minimum(roster))


def opening(roster):
    return ["opened", *(roster[k] for k in ("day", "root", "w", "x", "f"))]


def compare(directory, report, pin, *, slot_ms=wire.DEFAULT_SLOT_MS):
    profile = load(directory / "profile.json")
    check(wire.pin(wire.start(profile, slot_ms=slot_ms)) == pin and report["bootstrap"] == hx(pin),
          "different anchor")
    # Older reports predate the selector and could only use the 300-second relay.
    check(report.get("slotMs", wire.DEFAULT_SLOT_MS) == slot_ms, "different delivery clock")
    lists = load(directory / "rosters.json")
    rosters = {r["day"]: r for r in lists}
    start_day = wire.FIRST_DAY
    check(len(rosters) == len(lists) and profile["firstRoster"]["root"] == rosters[start_day]["root"],
          "different first roster or repeat")
    records = [json.loads(line) for line in (directory / "records.jsonl").read_bytes().splitlines()]
    records = [r for r in records if r["seenAtHeight"] <= report["heights"]]
    bills = report["receipts"]
    check_takeover(report, bills)
    check(len({b["tx"] for b in bills}) == len(bills) and sum(b["gas"] for b in bills) == report["gas"]
          and sum(b["size"] for b in bills) == report["size"], "wrong receipt totals")
    state = Finality()
    previous = dict(height=0, slot=0, root=profile["anchorRoot"], nextRoot=ZERO)
    authorized = {start_day: previous["root"]}
    opened = set()
    targets = {}
    seen = defaultdict(set)
    history = sha256()
    masks = Counter()
    votes = Counter()
    checkpoints, decisions, changes = [], [], []
    rosters_seen = {start_day: totals(rosters[start_day])}
    backups = 0
    for pos, bill in enumerate(bills, 1):
        check(pos == bill["number"], "out of order receipt")
        events = []
        if pos == 1:
            check(bill["action"] == "feed", "missing initial receipt")
            events.append(["authorized", start_day, rosters[start_day]["root"], previous["root"]])
        elif pos == 2:
            check(bill["action"] == "reader", "missing reader")
        elif bill["action"] == "roster":
            day = bill["day"]
            check(day not in opened, "repeated list")
            events.append(opening(rosters[day]))
            opened.add(day)
        else:
            check(bill["action"] == "relay" and bill["first"] == previous["height"] + 1
                  and bill["first"] <= bill["height"] <= report["heights"], "nonconsecutive receipt")
            for height in range(bill["first"], bill["height"] + 1):
                row = load(directory / f"{height}.json")
                slot = row["slot"]
                epoch = slot // 8
                day = day_at(epoch, slot_ms=slot_ms)
                fields = wire.state(row["state"])
                check_slot(row, previous["slot"], fields, slot_ms=slot_ms)
                check(row["height"] == height and row["parent"] == previous["root"] and row["epoch"] == epoch
                      and row["day"] == day and row["network"] == profile["network"]
                      and row["rule"] == day - start_day + 1, "different source link")
                check(fields[:5] == (raw(profile["network"]), row["rule"], height, row["timeMs"], epoch)
                      and hx(fields[11]) == rosters[day]["root"]
                      and hx(fields[16]) == profile["schedule"][row["rule"] - 1]["activatedRoot"]
                      and hx(keccak(raw(row["state"]))) == row["stateCommitment"], "different state")
                block = raw(row["raw"])
                history.update(len(block).to_bytes(8, "big"))
                history.update(block)
                for target in range((previous["slot"] + 7) // 8, (slot + 7) // 8):
                    targets[target] = previous
                for completed in range(previous["slot"] // 8, epoch):
                    source = state.finalized
                    current, prior = state.curr_weight, state.prev_weight
                    hits = state.step(completed, rosters, targets, slot_ms=slot_ms)
                    masks.update(hits)
                    decisions.append(dict(epoch=completed, at=height, slot=slot, previous=prior, current=current,
                                          needed=minimum(rosters[day_at(completed, slot_ms=slot_ms)]), rules=hits,
                                          bits=state.bits, finalized=state.finalized[0]))
                    if state.finalized == source:
                        continue
                    e, root = state.finalized
                    point = targets[e]
                    check(point["root"] == root, "wrong finalized target")
                    events.append(["final", e, root, point["height"]])
                    checkpoints.append(dict(epoch=e, root=root, slot=point["slot"], height=point["height"],
                                            seenAtHeight=height, seenAtSlot=slot))
                    if point["nextRoot"] != ZERO:
                        next_day = day_at(point["slot"] // 8, slot_ms=slot_ms) + 1
                        if next_day not in authorized:
                            roster = rosters.get(next_day)
                            authorized[next_day] = root
                            events.append(["authorized", next_day, point["nextRoot"], root])
                            if roster is not None:
                                check(point["nextRoot"] == roster["root"], "changed incoming roster")
                                changes.append(transition(next_day, roster, rosters_seen[next_day-1], point, row,
                                                          slot_ms=slot_ms))
                                rosters_seen[next_day] = totals(roster)
                check(day in authorized and day in opened, "self-authorized day")
                check(row["proposer"] in rosters_seen[day], "unknown proposer")
                include(row, state, rosters, targets, seen, votes, slot_ms=slot_ms)
                state.check_row(row)
                backups += int(row["rank"] > 0)
                previous = dict(height=height, slot=slot, root=row["root"], nextRoot=hx(fields[12]))
                events.append(["relayed", height, slot, row["root"]])
            check((bill["slot"], bill["epoch"]) == (previous["slot"], state.finalized[0]), "wrong receipt head")
        check(events == bill["events"], f"different event at receipt {pos}")
    check(len(records) == len(checkpoints) == report["finalized"] > 0, "different finalization count")
    for step, actual in zip(records, checkpoints, strict=True):
        check(all(step[k] == v for k, v in actual.items()), "different finalization order")
    check(report["final"] == [*state.finalized, checkpoints[-1]["height"]]
          and report["heights"] == previous["height"] and backups == report["backups"]
          and report["skipped"] == previous["slot"] - previous["height"], "wrong last head")
    for decision in decisions:
        e = decision["epoch"]
        entries = rosters_seen[day_at(e, slot_ms=slot_ms)]
        decision["absent"] = sorted(entries.keys() - seen[e])
        decision["complete"] = e + 2 <= previous["slot"] // 8
    return dict(bootstrap=hx(pin), slotMs=slot_ms, historySha256=history.hexdigest(), heights=previous["height"],
                skipped=report["skipped"], backups=backups, finalized=len(checkpoints), events=sum(len(b["events"]) for b in bills),
                votes=dict(votes), masks=dict(masks), handover=report["takeover"],
                days=changes, epochs=decisions, finalizations=checkpoints)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("pin", type=raw)
    parser.add_argument("--slot-ms", type=int, choices=wire.SLOT_MS, default=wire.DEFAULT_SLOT_MS,
                        help="native protocol milliseconds per slot (default 300000)")
    arguments = parser.parse_args()
    print(json.dumps(compare(arguments.directory, load(arguments.report), arguments.pin,
                             slot_ms=arguments.slot_ms)))
