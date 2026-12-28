"""Replay one sealed turnover history on a fresh local chain and compare before and after each switch."""

import argparse
import json
import shutil
import sys
from pathlib import Path

from eth_abi import decode

from reader.codec import blob, check, parse
from tools.r19.daily_cost import chain
from tools.r19.native_relay import FFG
from tools.r19.shs_cost import Lab

from . import action, signed, turn
from .compare_day2 import _finality, _point
from .replay import NAME, ZERO


def _membership(profile, clock, lists):
    """Compare the authenticated output with this trial's predicted daily wallet weights."""
    initial = lists[clock.first_day]
    check(
        len(initial) == len({e[0] for e in initial}) == 6, "non-unique initial accounts"
    )
    ids = {e[0]: e[:6] for e in initial}
    for day, entries in list(lists.items())[1:]:
        item = profile["syntheticDays"][day - clock.first_day - 1]
        weights = {
            blob(r["wallet"], 20).rjust(32, b"\0"): r["tdh"] for r in item["wallets"]
        }
        check(
            len(entries) == len(weights) == len(item["wallets"])
            and {e[0]: e[-1] for e in entries} == weights,
            f"different membership or weights on day {day}",
        )
        check(
            all(ids.get(e[0]) == e[:6] for e in entries),
            "different key, account or activity",
        )
    old, new, later = (lists[clock.first_day + i] for i in (19, 20, 21))
    lost = [i for i, e in enumerate(old) if not any(o[3] == e[3] for o in new)]
    check(
        [len(old), len(new), len(later)] == [6, 5, 5] and len(lost) == 1,
        "no one-key turnover",
    )
    return lost[0], old[lost[0]][3]


def compare(directory, closed, blocks, artifacts, *, receipts=None):
    directory = Path(directory).resolve(strict=True)
    if receipts is not None:
        receipts = Path(receipts).resolve()
        check(
            not receipts.exists()
            and not receipts.is_relative_to(Path(__file__).resolve().parents[2])
            and not receipts.is_relative_to(directory)
            and shutil.disk_usage(receipts.parent).free > 19 * 2**30,
            "use a fresh external receipt path",
        )
    source = turn.load(directory, turn.PROFILE, closed, blocks, turn.PIN)
    clock, pin, _initial, lists, frames, openings = source
    hashes = parse(signed._read(directory, "CLOSED.json", closed))["sha256"]

    def member(name):
        return signed._read(directory, name, hashes[name])

    profile = parse(member("profile.json"))
    states = action._state_rows(member("history/states.json"), profile["lastSlot"])
    print(
        "Imported",
        len(frames),
        "blocks,",
        len(openings),
        "opening groups, final three sizes",
        [len(v) for v in list(lists.values())[-3:]],
        file=sys.stderr,
        flush=True,
    )
    switches = (profile["activationSlot"], profile["activationSlot"] + clock.slots)
    switch_days = {clock.first_day + s // clock.slots for s in switches}
    points = {s + offset for s in switches for offset in (-24, -8, -1, 0, 8, 16, 24)}
    stops = {
        row["height"]
        for row in states
        if row["slot"] in openings or row["slot"] in points
    }
    matched, snapshots, refused = set(), {}, {}

    class Comparison(Lab):
        def push(self, name, method, *args, **kw):
            if method == "openRoster" and args[0] in switch_days:
                day, entries = args
                prior = self.call(NAME, "head")
                authorized = self.call(NAME, "authorized", day)
                check(authorized != ZERO, "no finalized old authorization")
                changed = [(*entries[0][:-1], entries[0][-1] + 1), *entries[1:]]
                for label, wrong in (
                    ("previousList", lists[day - 1]),
                    ("changedWeight", changed),
                ):
                    super().push(
                        NAME, "openRoster", day, wrong, seat=2, refused="WrongRoster()"
                    )
                    refused[f"{label}-{day}"] = self.receipts[-1]["gas"]
                    check(
                        self.call(NAME, "head") == prior
                        and self.call(NAME, "authorized", day) == authorized
                        and self.call(NAME, "roster", day)[:32] == ZERO,
                        "refusal changed accepted state",
                    )
            result = super().push(name, method, *args, **kw)
            if method != "relay" or kw.get("refused"):
                return result
            height = args[0][-1][1][2]
            self.receipts[-1].update(first=args[0][0][1][2], last=height)
            row = states[height]
            slot = row["slot"]
            (state,) = decode([FFG], self.call(NAME, "finality"))
            check(
                state[2] == _point(row["justified"])
                and state[3] == _point(row["finalized"])
                and self.call(NAME, "mix") == blob(row["randaoMix"]),
                f"different state at {slot}",
            )
            proof = openings.get(slot, {}).get("0x0c1a")
            if proof is not None:
                check(
                    slot not in matched and state == _finality(proof),
                    "different finality preimage",
                )
                matched.add(slot)
            if slot in points:
                snapshots[slot] = {
                    "height": height,
                    "justified": state[2][0],
                    "finalized": state[3][0],
                    "previousWeight": state[4],
                    "currentWeight": state[5],
                }
            if slot % clock.slots == 0 or slot in points:
                print(
                    slot,
                    "J",
                    state[2][0],
                    "F",
                    state[3][0],
                    "weights",
                    *state[4:6],
                    file=sys.stderr,
                    flush=True,
                )
            return result

    with chain() as rpc:
        lab = Comparison(rpc, Path(artifacts).resolve(strict=True))
        result = turn.install(lab, source, stops=stops)
        check(
            matched == {s for s, group in openings.items() if s and "0x0c1a" in group},
            "missing comparison",
        )
        old_index, old_id = _membership(profile, clock, lists)
        for epoch in range(switches[0] // 8, profile["lastSlot"] // 8 + 1):
            check(
                not decode(["bool"], lab.call(NAME, "seen", epoch, old_id))[0],
                "removed key participated in a new duty",
            )
        totals = {}
        for day, entries in lists.items():
            root, n, w, x, f = decode(
                ["bytes32", "uint256", "uint64", "uint64", "uint64"],
                lab.call(NAME, "roster", day),
            )
            check(
                root == lab.call(NAME, "authorized", day) != ZERO
                and n == len(entries)
                and w == sum(e[6] for e in entries)
                and x == sum(e[6] for e in entries if e[1])
                and f == sum(e[6] for e in entries if e[2]),
                "different roster totals",
            )
            totals[day] = [n, w, x, f]
        lab.push(NAME, "relay", frames[-1:], seat=2, refused="WrongBranch()")
        refused["duplicate"] = lab.receipts[-1]["gas"]
        check(
            lab.call(NAME, "head") == result["heads"][len(frames)][1],
            "head changed after duplicate",
        )
        accepted = [r for r in lab.receipts if r["accepted"]]
        check(
            len(lab.receipts) == len(accepted) + len(refused) and len(refused) == 5,
            "receipt count",
        )
        check(
            [
                h
                for r in accepted
                if r["action"] == "R20Relay.relay"
                for h in range(r["first"], r["last"] + 1)
            ]
            == list(range(1, len(frames) + 1)),
            "incomplete relay coverage",
        )
        report = {
            "profileSha256": turn.PROFILE,
            "bootstrap": "0x" + pin.hex(),
            "closedSha256": closed,
            "blocksSha256": blocks,
            "frames": len(frames),
            "openingGroups": len(openings),
            "observed": len(result["observations"]),
            "comparedFinality": len(matched),
            "verifiedRealizations": len(result["verifiedRealizations"]),
            "switches": snapshots,
            "previousListSupport": [r[2] for r in result["authorizations"].values()],
            "departedIndex": old_index,
            "departedKeyId": "0x" + old_id.hex(),
            "rosterCountWxf": totals,
            "acceptedReceipts": len(accepted),
            "gas": sum(t["gas"] for t in accepted),
            "refusalGas": refused,
            "peakGas": max(t["gas"] for t in accepted),
            "peakBytes": max(t["size"] for t in accepted),
        }
        if receipts is not None:
            with receipts.open("x", encoding="utf-8") as stream:
                json.dump(
                    {"summary": report, "receipts": lab.receipts},
                    stream,
                    sort_keys=True,
                    indent=2,
                )
                stream.write("\n")
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sealed", type=Path)
    parser.add_argument("closed_sha256")
    parser.add_argument("blocks_sha256")
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("--receipts", type=Path)
    args = parser.parse_args()
    summary = compare(
        args.sealed,
        args.closed_sha256,
        args.blocks_sha256,
        args.artifacts,
        receipts=args.receipts,
    )
    print(json.dumps(summary, sort_keys=True))
