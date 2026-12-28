"""Checked derivation of the bounded local BLS compact replay."""

import json
import shutil
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import ROOT, replace
from research.r20_native.build import (
    NATIVE,
    external_body,
    forge,
    generate,
    put,
    rename,
)

HERE = Path(__file__).resolve().parent
DIR = Path("test/r19/compact")
PINS = json.loads((ROOT / "research/long_link/sources.json").read_bytes())


def original(name):
    data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
    check(
        sha256(data).hexdigest() == PINS[name.as_posix()],
        "changed dependency " + str(name),
    )
    return data.decode()


def between(code, first, end, insertion):
    check(
        code.count(first) == code.count(end) == 1
        and code.index(first) < code.index(end),
        "different source anchors",
    )
    return code[: code.index(first)] + insertion + code[code.index(end) :]


def proofs(clock):
    src = original(DIR / "LinkProofs.sol")
    src = replace(
        src, "contract LinkProofs {", "contract R20Proofs {\n    constructor() {}"
    )
    first = next((s // 8 for v, s in clock.changes if v >= 3), 2**64 - 1)
    src = replace(src, "return 72;", f"return {first};")
    src = replace(src, "14 : 9", "13 : 9")
    src = replace(src, "i < 5", "i < 4")
    return src.replace("[5] ", "[4] ")


def compact(clock, pin, proof_pin, native):
    src = original(DIR / "CompactLink.sol")
    src = (
        rename(src)
        .replace("CompactLink", "R20Compact")
        .replace("LinkProofs", "R20Proofs")
    )
    src = replace(
        src,
        "contract R20Compact is IStateBridge {",
        "contract R20Compact is IStateBridge, FinalizedArchive {",
    )
    src = replace(
        src,
        "/// Experimental verifier",
        """import {FinalizedArchive, IFinalizedArchive, Observation}
    from "../../../research/r20/FinalizedArchive.sol";

/// Experimental verifier""",
    )
    src = replace(
        src,
        "public immutable bootstrap;",
        "public immutable override(IStateBridge, IFinalizedArchive) bootstrap;",
    )
    src = replace(src, "20746 * 86400000", f"{clock.first_day} * 86400000")
    check(src.count("bytes32[18]") == 2, "different schedule shape")
    src = src.replace("bytes32[18]", f"bytes32[{clock.changes[-1][0]}]")
    src = between(src, "    event Justified(", "    event Realized(", "")
    src = between(
        src,
        "    constructor(",
        "    function latest()",
        f"""    constructor(bytes32 expected, Start memory start, address body, R20Proofs helper) {{
        if (block.chainid != _destination() || expected != 0x{pin.hex()}
            || keccak256(abi.encode(start)) != expected || address(helper).codehash != 0x{proof_pin.hex()}
            || start.files == 0 || start.releaseSha256 == 0 || start.state.networkId == 0
            || start.state.nativeTime != T0 || start.state.ruleScheduleRoot != start.schedule[0]
            || start.activation != keccak256(abi.encode(keccak256("6529.ChainActivation.v1"), start.state.networkId, start.root))) {{
            revert BadBootstrap();
        }}
        R20Evidence evidence = new R20Evidence(body);
        if (start.root == 0 || evidence.anchor(start.header, start.state) != start.root) revert BadBootstrap();
        verifier = evidence;
        network = start.state.networkId;
        bootstrap = expected;
        openings = helper;
"""
        + native[
            native.index("        for (uint256 i; i < ") : native.index(
                "        authorized["
            )
        ].replace("WrongBootstrap()", "BadBootstrap()")
        + """
        accepted = _record(start.state, start.root);
        authorized[_day(0)] = accepted.rosterRoot;
        emit Authorized(_day(0), accepted.rosterRoot, accepted.blockRoot);
    }

""",
    )
    calendar = native[
        native.index("    function _slotMs()") : native.index("    function _seed(")
    ]
    src = between(
        src,
        "    function _slotMs()",
        "    function _fields(",
        calendar.replace("WrongBranch()", "BadBlock()"),
    )
    src = replace(src, "_day(slot) - 20745", "_version(slot)")
    src = replace(src, "slot * 300000", "slot * _slotMs()")
    src = replace(src, "slot % 288 < 264", "slot % _slotsPerDay() < _fixSlot()")
    src = replace(
        src, "(slot / 288 + 1) * 288", "(slot / _slotsPerDay() + 1) * _slotsPerDay()"
    )
    src = between(
        src,
        "            keccak256(abi.encode(bootstrap,",
        "    function _point(",
        """            bytes32(0),
            21
        );
    }

""",
    )
    src = replace(
        src,
        "        // Both profiles start the proposer window on their third day.\n"
        "        if (epoch < (_slotMs() == 30000 ? 720 : 72)) return;",
        "        if (_version(epoch * 8) < 3 || epoch < 7 || epoch - 7 < b.ffg.oldestEpoch) return;",
    )
    src = replace(src, "i < 5", "i < 4")
    src = replace(
        src,
        "if (d.root == 0 || size !=",
        "if (d.root == 0 || d.root != authorized[_day(e * 8)] || size !=",
    )
    src = between(
        src,
        "        if (v / 8 != w.epoch",
        "        bytes[] memory keys",
        """        uint64 epoch = v / 8;
        bool previous = epoch + 1 == w.endorsedEpoch;
        if ((!previous && epoch != w.endorsedEpoch) || v >= nowSlot || epoch < w.base.ffg.oldestEpoch) {
            revert BadVote();
        }
        uint32[] memory indices = d.committee(network, v, previous ? w.base.previousSeed : w.base.seed);
""",
    )
    src = replace(
        src,
        "        uint64 active;",
        """        uint32 included = previous ? w.base.seen : w.seen;
        uint64 active;""",
    )
    src = replace(src, "(w.seen & bit)", "(included & bit)")
    src = replace(src, "w.seen |= bit;", "included |= bit;")
    src = replace(
        src,
        "        if (vote.target == w.target) {",
        """        if (previous) w.base.seen = included;
        else w.seen = included;
        if (vote.target == (previous ? w.base.target : w.target)) {""",
    )
    src = replace(src, "nowSlot / 8, w.epoch,", "nowSlot / 8, epoch,")
    src = between(
        src,
        "        if (w.epoch == w.endorsedEpoch) emit Justified",
        "        w.base.ffg = n;",
        """
        Ffg.retain(n, Ffg.retentionFloor(w.epoch + 1, 2, _version((w.epoch + 1) * 8) < 3 ? 0 : 4));
""",
    )
    src = replace(src, "        w.seen = w.base.seen;\n", "")
    src = between(
        src,
        "    function _link(",
        "    function advance(",
        (HERE / "finish.sol.inc").read_text() + "\n",
    )
    return replace(src, "links.length == 0 || links.length > 18", "links.length != 1")


def build(dest, clock, pin):
    dest = Path(dest).resolve()
    check(shutil.disk_usage(dest.parent).free > 19 * 2**30, "disk reserve")
    work = generate(dest, clock)
    for name in (Path("src/Outbox.sol"), Path("test/r19/state/NativeHistory.sol")):
        put(work, name, original(name))
    put(work, DIR / "R20Proofs.sol", proofs(clock))
    external_body(work, pin)
    forge(work, "build", (DIR / "R20Proofs.sol").as_posix())
    out = work / "work/foundry-out"
    proof = json.loads((out / "R20Proofs.sol/R20Proofs.json").read_bytes())
    proof_pin = keccak(bytes.fromhex(proof["deployedBytecode"]["object"][2:]))
    native = (work / NATIVE / "R20Relay.sol").read_text()
    put(work, DIR / "R20Compact.sol", compact(clock, pin, proof_pin, native))
    forge(work, "build", (DIR / "R20Compact.sol").as_posix())
    for name in ("R20Body", "R20Evidence", "R20Proofs", "R20Compact"):
        item = json.loads((out / f"{name}.sol/{name}.json").read_bytes())
        sizes = [
            (len(item[k]["object"]) - 2) // 2 for k in ("bytecode", "deployedBytecode")
        ]
        print(name, *sizes, flush=True)
        check(sizes[0] < 46000 and sizes[1] <= 24576, "size bound exceeded")
    return out
