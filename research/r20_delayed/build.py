"""Derive a separate, finite verifier for a single sealed native clock and genesis."""

import json
import shutil
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import replace
from research.r20_compact.build import DIR, between, compact, original
from research.r20_late import build as late
from research.r20_native.build import NATIVE, external_body, forge, generate, put
from research.r20_native.day1 import PIN

HERE = Path(__file__).resolve().parent
CLOCK = late.CLOCK


def helper():
    src = late.helper().replace("LateProofs", "DelayedProofs")
    src = replace(src, "import {StateFields}", "import {StateFields, StateV2}")
    src = between(src, "        uint32[4] prior;", "    function _get32(", "    }\n\n")
    return between(
        src,
        "    function base(",
        "    function step(",
        (HERE / "transition.sol.inc").read_text() + "\n",
    )


def adapt(original_src):
    src = (
        late.adapt(original_src)
        .replace("R20Late", "R20Delayed")
        .replace("LateProofs", "DelayedProofs")
    )
    src = replace(src, "            22\n", "            23\n")
    src = between(src, "    function _finish(", "    function _parent(", "")
    src = between(
        src,
        "        w.epoch = e.epoch + 1;",
        "        w.height = f.height;",
        """        w.epoch = e.epoch + (e.slot == 312 ? 2 : 1);
        w.endorsedEpoch = w.epoch + 1;
        uint64 span = e.slot == 312 ? 23 : 15;
        if (f.height != e.height + span || w.slot != e.slot + span || f.epoch != w.epoch
            || f.rosterRoot != d.root || p.fieldsHash == 0) revert BadSequence();
""",
    )
    src = between(src, "    function _initialVoteSet(", "    function _endorse(", "")
    src = between(
        src, "        _initialVoteSet(w.base, d);", "        // Reconstruct T", ""
    )
    src = between(
        src,
        "        bool late = e.slot",
        "        bytes32 future =",
        """        bool late = e.slot == 304;
        bool delayed = e.slot == 312;
        if (!((old.slot == 0 && e.slot == 264) || (old.slot == 264 && late)
              || (old.slot == 304 && e.slot == 320) || ((old.slot == 264 || old.slot == 304) && delayed))
            || e.height != e.slot || e.rule > 2 || day != _day(e.slot + (delayed ? 31 : late ? 24 : 23))
            || link.suffix.length != (late ? 9 : 8) || link.successor.length != 0) revert BadSequence();
        R20Roster.Day storage d = _list(day, link.current);
        if (d.root != e.rosterRoot || d.ids.length != 6) revert BadRoster();
        Work memory w = _parent(link.parent, e, d);
""",
    )
    src = replace(src, "!= e.slot + 16 + i", "!= w.slot + 1 + i")
    src = between(
        src,
        "        w.base = openings.base(",
        "        _endorse(w,",
        """        uint64[6] memory eligible;
        for (uint256 i; i < 6; ++i) if (d.active[i]) eligible[i] = d.weights[i];
        w.base = openings.base(DelayedProofs.Input(old, e, link.selected.state, link.parent.state,
            w.tip, observed[328], eligible, Ffg.Weights(d.w, d.x, d.f, true)), link.ancestry, link.proofs);
""",
    )
    return replace(
        src,
        "        supportedSlot = w.slot;",
        """        if (w.slot <= supportedSlot) revert BadSequence();
        if (late) observed[328] = w.tip;
        supportedSlot = w.slot;""",
    )


def build(dest, clock=CLOCK, pin=PIN):
    dest = Path(dest).resolve()
    check(
        pin == PIN
        and clock == CLOCK
        and shutil.disk_usage(dest.parent).free > 19 * 2**30,
        "wrong setup",
    )
    work = generate(dest, clock)
    # No backup or account-ordered slot exists in these two rules. Preserve
    # account, first, active and weight in the full roster commitment.
    path = NATIVE / "R20Roster.sol"
    roster = (work / path).read_text()
    for line in (
        "d.accounts.push(e.account);",
        "d.first.push(e.first);",
        "d.accountOrder = byAccount(entries);",
    ):
        roster = replace(roster, line, "")
    put(work, path, roster)
    config = Path("foundry.toml")
    put(
        work,
        config,
        replace(
            (work / config).read_text(), "optimizer_runs = 200", "optimizer_runs = 1"
        ),
    )
    for name in (Path("src/Outbox.sol"), Path("test/r19/state/NativeHistory.sol")):
        put(work, name, original(name))
    put(work, DIR / "DelayedProofs.sol", helper())
    external_body(work, pin)
    forge(work, "build", (DIR / "DelayedProofs.sol").as_posix())
    out = work / "work/foundry-out"
    proof = json.loads((out / "DelayedProofs.sol/DelayedProofs.json").read_bytes())
    proof_pin = keccak(bytes.fromhex(proof["deployedBytecode"]["object"][2:]))
    native = (work / NATIVE / "R20Relay.sol").read_text()
    put(work, DIR / "R20Delayed.sol", adapt(compact(clock, pin, proof_pin, native)))
    forge(work, "build", (DIR / "R20Delayed.sol").as_posix())
    for name in ("R20Body", "R20Evidence", "DelayedProofs", "R20Delayed"):
        item = json.loads((out / f"{name}.sol/{name}.json").read_bytes())
        sizes = [
            (len(item[k]["object"]) - 2) // 2 for k in ("bytecode", "deployedBytecode")
        ]
        print(name, *sizes, flush=True)
        check(sizes[0] < 46000 and sizes[1] <= 24576, "size bound exceeded")
    return out
