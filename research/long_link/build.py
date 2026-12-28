"""Compile two finite variants in fresh private trees. Leave the source checkout unchanged."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path

from reader.codec import check

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REC = "test/r19/compact/RecoveryLink.sol"
BASE = "test/r19/compact/CompactLink.sol"
PIN = "0xa8625f1f4f6de786b51861e573e39b0ba8c3e4fa66de14b93ff65f33fb94e1fb"
MODES = ("loop", "marker")


def replace(source, old, new):
    check(source.count(old) == 1, "unexpected prototype")
    return source.replace(old, new)


def build(dest, mode):
    check(mode in MODES and not dest.exists(), "expected a fresh private build")
    dest.mkdir()
    for path, pin in json.loads((HERE / "sources.json").read_bytes()).items():
        data = (ROOT / path).read_bytes()
        check(sha256(data).hexdigest() == pin, "source mismatch " + path)
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    pin = PIN
    horizon = 366
    generation = mode == "marker"
    base = (dest / BASE).read_text()
    rec = (dest / REC).read_text()
    # This profile keeps rule 18 after the eighteenth day. Change the
    # calendar only in the lab subclass, preserving the native day rules.
    rec = replace(rec, "next > 20763", f"next > {20746 + horizon}")
    original_constructor = """        CompactLink(expected, start, initial, helper)
    {}"""
    methods = """
        CompactLink(expected, start, initial, helper)
    {
        // A caller changing the genesis, initial state, 18 roots or helper
        // cannot repair the constructor by supplying its own matching pin.
        if (expected != __PIN__ || initial.state.height != 0 || block.chainid != 31337) revert BadBootstrap();
    }

    function _day(uint64 slot) internal pure override returns (uint32) {
        if (slot >= __SLOTS__) revert BadBlock();
        // This lab covers only days 20746 through __END__.
        // forge-lint: disable-next-line(unsafe-typecast)
        return 20746 + uint32(slot / 288);
    }

    function _fields(StateFields memory s, uint64 slot) internal view override {
        uint32 version = _day(slot) - 20745;
        if (version > 18) version = 18;
        if (
            s.networkId != network || s.epoch != slot / 8 || s.height > slot || s.nativeTime != T0 + slot * 300000
                || s.rosterRoot == 0 || s.ruleVersion != version || s.ruleScheduleRoot != schedule[version - 1]
        ) revert BadBlock();
        if (slot % 288 < 264) {
            if (s.nextRosterRoot != 0 || s.nextRosterHeight != 0) revert BadBlock();
        } else if (s.nextRosterRoot == 0 || s.nextRosterHeight != (slot / 288 + 1) * 288) {
            revert BadBlock();
        }
    }"""
    methods = (
        methods.replace("__PIN__", pin)
        .replace("__SLOTS__", str(288 * (horizon + 1)))
        .replace("__END__", str(20746 + horizon))
    )
    rec = replace(rec, original_constructor, methods)
    if generation:
        # Retain the same mapping slot for direct/current authority. The
        # inherited verifier only sees this mapping, never a prepared entry.
        base = replace(
            base,
            "mapping(uint32 => bytes32) public authorized;",
            "mapping(uint32 => bytes32) internal _direct;",
        )
        base = base.replace("authorized[", "_direct[")
        rec = rec.replace("authorized[", "_direct[")
        rec = replace(
            rec,
            "    uint32 public publishedThrough;",
            """    uint32 public publishedThrough;
    mapping(bytes32 => uint32) private committedThrough;

    /// A step remains private unless its precise origin was committed
    /// through this day. prepare() cannot replace published days.
    function authorized(uint32 day) public view returns (bytes32) {
        if (day > publishedThrough) return 0;
        bytes32 current = _direct[day];
        if (current != 0) return current;
        Step storage step = steps[day];
        if (step.scope == 0 || day > committedThrough[step.scope]) return 0;
        return step.roster;
    }""",
        )
        rec = replace(
            rec,
            """        for (uint32 d = publishedThrough + 1; d < day; ++d) {
            if (steps[d].scope != tag) revert BadSequence();
            _direct[d] = steps[d].roster;
        }""",
            """        // Each step depends on its predecessor from exactly tag.
        // A shorter publication only commits through its own day.
        if (day > publishedThrough) committedThrough[tag] = day;""",
        )
        (dest / BASE).write_text(base, newline="\n")
    (dest / REC).write_text(rec, newline="\n")
    subprocess.run(
        ["forge", "build", "--root", str(dest), "--offline", "-j", "2"],
        cwd=dest,
        stdin=subprocess.DEVNULL,
        check=True,
    )
    return dest / "work/foundry-out"
