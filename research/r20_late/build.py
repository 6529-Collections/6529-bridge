"""Derive a separate, finite verifier for a single sealed native clock and genesis."""

import json
import shutil
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import replace
from research.r20_compact.build import DIR, between, compact, original, proofs
from research.r20_native.build import NATIVE, Clock, external_body, forge, generate, put
from research.r20_native.day1 import PIN

HERE = Path(__file__).resolve().parent
CLOCK = Clock(20746, 300000, tuple((i + 1, i * 288) for i in range(18)), 18)


def helper():
    src = proofs(CLOCK).replace("R20Proofs", "LateProofs")
    src = replace(src, "epoch >= _thirdRule() ? 13 : 9", "epoch == 40 ? 12 : 9")
    return replace(
        src,
        "    function realized(",
        """    function step(Ffg.State calldata beforeStep, uint64 epoch, bytes32 prior, bytes32 target, Ffg.Weights calldata totals)
        external pure returns (Ffg.State memory next)
    {
        next = Ffg.step(beforeStep, epoch, prior, target, totals, totals);
        Ffg.retain(next, Ffg.retentionFloor(epoch + 1, 2, 0));
    }

    function participation(bytes32 root, bytes calldata proof, uint32 bits, uint256 members) external pure {
        (uint32 actual, uint8 size) = _seen(root, 40, proof);
        if (members != 6 || size != 1 || actual != bits || (bits >> members) != 0) revert BadOpening();
    }

    function realized(""",
    )


def adapt(src):
    src = src.replace("R20Compact", "R20Late").replace("R20Proofs", "LateProofs")
    src = replace(src, "            21\n", "            22\n")
    src = replace(
        src,
        "        uint64 epoch = v / 8;",
        """        if (nowSlot == 328 && v != 327) revert BadVote();
        uint64 epoch = v / 8;""",
    )
    src = between(
        src,
        "        if (atSlot >= 4896)",
        "        if (atSlot >= 288)",
        "        if (atSlot >= 576) revert BadBlock();\n",
    )
    src = between(
        src,
        "        actors.proposer(",
        "        bytes[] memory items;",
        """        // Rules 1 and 2 use the same primary with no backup or activity window.
        if (s.ruleVersion > 2 || actors.w == 0) revert BadBlock();
        bytes32 seed = s.epoch == w.endorsedEpoch ? w.base.seed : w.base.nextSeed;
        uint256 draw = uint256(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, next, seed)));
        if (actors.ids[actors.pick(type(uint256).max, draw % actors.w, false)] != id) revert BadBlock();
""",
    )
    src = replace(
        src,
        "Ffg.step(w.base.ffg, w.epoch, root, w.target, totals, totals)",
        "openings.step(w.base.ffg, w.epoch, root, w.target, totals)",
    )
    src = between(src, "        Ffg.retain(n,", "        w.base.ffg = n;", "")
    # The finite trial ends on day two. The proposer window starts under
    # Rule 3 and cannot be used in any accepted input of this deployment.
    src = between(src, "    function _installWindow(", "    function _vote(", "")
    src = replace(src, "        _installWindow(w.endorsedEpoch, w.base);", "")
    src = between(
        src,
        "    // Evidence through the last old slot",
        "    event Supported(",
        (HERE / "late.sol.inc").read_text() + "\n",
    )
    src = between(
        src,
        "        if (e.epoch <= old.epoch",
        "        R20Roster.Day storage d = _list",
        """        bool late = e.slot == 304;
        // A later independent proof may select E320 only after a fresh
        // check of realization and support. Never infer it from E304.
        if (!((old.slot == 0 && e.slot == 264) || (old.slot == 264 && late)
              || (old.slot == 304 && e.slot == 320)) || e.height <= old.height
            || e.rule > 2 || day != _day(e.slot + (late ? 24 : 23))
            || link.suffix.length != (late ? 9 : 8) || link.proofs.length != (late ? 12 : 9)
            || link.successor.length != 0) revert BadSequence();
""",
    )

    src = between(
        src,
        "        for (uint256 i = 1; i < link.suffix.length;",
        "        emit Supported(",
        """        for (uint256 i = 1; i < 8; ++i) _signed(w, link.suffix[i], w.slot + 1, d);
        openings.realized(w.tip, link.proofs[8], w.base.ffg);
        uint64 weight = w.base.ffg.currentWeight;
        if (late) weight = _late(w, link, d, e);
        else if (!Ffg.justified(weight, Ffg.Weights(d.w, d.x, d.f, true))) revert BadLink();
""",
    )
    return between(
        src,
        "        // T is the checked realization header",
        "        supportedSlot = w.slot;",
        "        // Record the actual terminal slot without backdating any credit.\n",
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
    put(work, DIR / "LateProofs.sol", helper())
    external_body(work, pin)
    forge(work, "build", (DIR / "LateProofs.sol").as_posix())
    out = work / "work/foundry-out"
    proof = json.loads((out / "LateProofs.sol/LateProofs.json").read_bytes())
    proof_pin = keccak(bytes.fromhex(proof["deployedBytecode"]["object"][2:]))
    native = (work / NATIVE / "R20Relay.sol").read_text()
    put(work, DIR / "R20Late.sol", adapt(compact(clock, pin, proof_pin, native)))
    forge(work, "build", (DIR / "R20Late.sol").as_posix())
    for name in ("R20Body", "R20Evidence", "LateProofs", "R20Late"):
        item = json.loads((out / f"{name}.sol/{name}.json").read_bytes())
        sizes = [
            (len(item[k]["object"]) - 2) // 2 for k in ("bytecode", "deployedBytecode")
        ]
        print(name, *sizes, flush=True)
        check(sizes[0] < 46000 and sizes[1] <= 24576, "size bound exceeded")
    return out
