"""Offline consumer checks for the two original pinned, gapless Rule 20 histories."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from eth_abi import encode

from identity.verify import member
from reader.codec import check, u
from research.r20.day_one_check import entries
from research.r20.model import OBS
from research.r20_bindings.codec import verify
from research.r20_bindings.day2 import _header
from research.r20_bindings.opening import member_v2
from research.r20_history_index import HistoryIndex
from research.r20_list import Activation
from research.r20_reuse import outbound
from tools.r19.daily_cost import hx
from . import turn
from .compare_day2 import _finality
from .replay import describe


def receipt(name):
    return json.loads(Path(__file__).with_name(name + "_receipt.json").read_bytes())


def authorized(frames, paths, fix, realized):
    """Cross-check the reported finality under the pinned realization header."""
    frame = frames[realized - 1]
    table = paths[realized]
    head, fields, words = _header(frame, table, "0x0c1a")
    proof = table["0x0c1a"]
    member(hx(proof), fields, words, bytes.fromhex("0c1a"))
    point = _finality(proof)[3]
    check(point == (fix // 8, describe(frames[fix - 1])[1]), "different finalized checkpoint")
    check(dict(at=realized, epoch=point[0], root=hx(point[1])) in frames.finalizations,
          "different archived realization")
    return head


def delivery(directory):
    """Build SDK inputs in memory. The independent observation pins live in the SDK test."""
    (_, _, _, _, frames, paths), action = outbound.load(directory)
    rows = []
    for slot in outbound.SLOTS:
        at = receipt("action")["selected"][str(slot // 8)]
        head = authorized(frames, paths, slot, at)
        f = frames[slot - 1]
        _, root, state_root, _ = describe(f)
        state = f[1]
        selected = (state[0], root, state_root, slot // 8, slot, slot, state[3],
                    state[1], state[-1], state[11], head, 20)
        observation = encode([OBS], [(selected, at, at, state[11])])
        rows.append(dict(observation=hx(observation), stateProof=hx(paths[slot][hx(action.key)])))
    return rows


def handover(source, activation):
    clock, _, _, lists, frames, paths = source
    day = clock.first_day + activation // clock.slots
    fix, at = activation - 24, activation - 8
    check(at < activation and len(frames) >= activation, "incomplete transition")
    head = authorized(frames, paths, fix, at)
    table = paths[fix]
    frame = frames[fix - 1]
    state = frame[1]
    key = bytes.fromhex("0c29") + u(day, 4)
    _, fields, words = _header(frame, table, hx(key))
    plan = member_v2(table[hx(key)], fields, words, key)

    def roster(d):
        k = bytes.fromhex("0c17") + u(d, 4)
        value = member(hx(table[hx(k)]), fields, words, k)
        return entries(d, lists[d], bytes.fromhex("0c170001") + value)

    old, new = roster(day - 1), roster(day)
    expected = Activation(old.root, activation, day, state[-1], state[1], 1)
    verify(key, plan, new.entries, expected, roster_ce=new.ce)
    check(state[11:14] == (old.root, new.root, activation)
          and frames[activation - 2][1][11] == old.root
          and frames[activation - 1][1][11] == new.root, "different rollover")
    return head, old, new


def restarts(directory, work):
    data = receipt("turn")
    source = turn.load(directory, turn.PROFILE, data["closedSha256"], data["blocksSha256"], turn.PIN)
    clock, pin, initial, _, frames, _ = source
    live = HistoryIndex(clock, initial, pin)
    results = []
    for activation in (5760, 6048):
        fix, at = activation - 24, activation - 8
        check(data["previousListSupport"][activation // clock.slots - 1] == at, "timing")
        head, old, new = handover(source, activation)
        end = activation + 1
        args = dict(end_root=describe(frames[end - 1])[1], accumulator=frames[end - 1][1][15])

        def read(index):
            # A saved history index does not confer authority. Reopen the permit
            # and both rosters and bind the finality observation to this branch.
            realized, prior, successor = handover(source, activation)
            roots = {h: describe(frames[h - 1])[1] for h in (fix, activation - 1, activation)}
            roots[at] = realized
            paths = [index.history(h, end, old_root=root, **args) for h, root in roots.items()]
            return prior.entries, successor.entries, paths

        cuts = (fix - 1, fix, at - 1, at, activation - 1, activation)
        for cut in cuts:
            live.extend(frames[live.count:cut])
            live.save(work / str(cut))
        live.extend(frames[live.count:end])
        expected = read(live)
        check(expected[:2] == (old.entries, new.entries), "different ordered entries")
        for cut in cuts:
            restored = HistoryIndex.load(
                work / str(cut), clock, initial, pin, count=cut,
                end_root=describe(frames[cut - 1])[1], accumulator=frames[cut - 1][1][15])
            restored.extend(frames[cut:end])
            check(read(restored) == expected, "different history after restart")
        # The old list is still a valid preimage for yesterday, never for tomorrow.
        day = clock.first_day + activation // clock.slots
        stale = {**source[3], day: source[3][day - 1]}
        try:
            handover((*source[:3], stale, *source[4:]), activation)
        except ValueError:
            pass
        else:
            raise ValueError("accepted stale roster")
        results.append(dict(activation=activation, realized=hx(head), restarts=len(cuts),
                            before=[old.count, old.w], after=[new.count, new.w]))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("delivery", "restarts"))
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    if args.mode == "delivery":
        print(json.dumps(delivery(args.archive)))
    else:
        with TemporaryDirectory() as tmp:
            print(json.dumps(restarts(args.archive, Path(tmp))))
