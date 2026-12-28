"""Generate a bounded local signed BLS relay from the reviewed native replay."""

import json
import subprocess
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import ROOT, replace

HERE = Path(__file__).resolve().parent
NATIVE = Path("test/r19/native")
PINS = json.loads((ROOT / "research/seats_prefix/sources.json").read_bytes())
PINS["test/r19/state/IStateBridge.sol"] = (
    "e951ff0a4c5fc64d1cd66e83eb3123304f623774af81797bac498e8a972ebb3c"
)
SHARED = (
    "foundry.toml",
    "src/StateV2.sol",
    "src/r19/StateProof.sol",
    "test/r19/state/IStateBridge.sol",
    "test/r19/CheckpointBls.sol",
    "test/r19/native/NativeFfg.sol",
)


@dataclass(frozen=True)
class Clock:
    first_day: int
    slot_ms: int
    # Version, activation slot.
    changes: tuple
    days: int

    def __post_init__(self):
        check(
            type(self.first_day) is int
            and type(self.days) is int
            and type(self.slot_ms) is int
            and self.slot_ms in (30000, 300000)
            and 0 < self.first_day < 100000
            and 0 < self.days <= 365,
            "unsupported clock",
        )
        check(
            self.changes and self.changes[0] == (1, 0) and self.changes[-1][0] <= 20,
            "unsupported schedule",
        )
        prev, last = 0, -1
        for version, slot in self.changes:
            check(
                type(version) is int
                and type(slot) is int
                and version > prev
                and slot > last
                and slot % 8 == 0
                and slot < self.days * self.slots,
                "invalid activation",
            )
            prev, last = version, slot

    @property
    def slots(self):
        return 86400000 // self.slot_ms


def original(name):
    path = Path(name)
    data = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
    check(
        sha256(data).hexdigest() == PINS[path.as_posix()],
        "different input " + str(path),
    )
    return data.decode()


def adapt_calendar(source, clock):
    n = clock.changes[-1][0]
    check(source.count("bytes32[18]") == 2, "unexpected schedule type")
    source = source.replace("bytes32[18]", f"bytes32[{n}]")
    source = replace(source, "i < 18;", f"i < {n};")
    versions = dict(clock.changes)
    for v in range(1, n + 1):
        if v not in versions:
            source = replace(
                source,
                "if (start.schedule[i] == 0)",
                f"if (i == {v - 1}) {{ if (start.schedule[i] != 0) revert WrongBootstrap(); continue; }}\n"
                "            if (start.schedule[i] == 0)",
            )
    source = source.replace("20746", str(clock.first_day))
    start, end = source.index("    // Compile-time"), source.index("    function _seed")
    cases = "\n".join(
        f"        if (atSlot >= {slot}) return {v};"
        for v, slot in reversed(clock.changes[1:])
    )
    return (
        source[:start]
        + f"""
    // Version changes and UTC rollover are independent.
    function _slotMs() internal pure returns (uint64) {{ return {clock.slot_ms}; }}
    function _slotsPerDay() internal pure returns (uint64) {{ return {clock.slots}; }}
    function _slotLimit() internal pure returns (uint64) {{ return {clock.days * clock.slots}; }}
    function _fixSlot() internal pure returns (uint64) {{ return {79200000 // clock.slot_ms}; }}
    function _day(uint64 atSlot) internal pure returns (uint32) {{
        if (atSlot >= _slotLimit()) revert WrongBranch();
        // At most 365 UTC days in this local replay.
        // forge-lint: disable-next-line(unsafe-typecast)
        return {clock.first_day} + uint32(atSlot / _slotsPerDay());
    }}
    function _version(uint64 atSlot) internal pure returns (uint32) {{
        if (atSlot >= _slotLimit()) revert WrongBranch();
{cases}
        return 1;
    }}

"""
        + source[end:]
    )


def adapt_relay(source, clock):
    source = adapt_calendar(source, clock)
    source = replace(
        source, "contract NativeRelay {", "contract NativeRelay is FinalizedArchive {"
    )
    source = replace(
        source,
        "/// One branch",
        """import {FinalizedArchive, Observation, FinalizedState, StateProof}
    from "../../../research/r20/FinalizedArchive.sol";

/// One branch""",
    )
    source = replace(
        source, "public immutable bootstrap;", "public immutable override bootstrap;"
    )
    source = replace(
        source,
        "head = start.root;",
        "head = start.root;\n        headState = StateV2.hash(start.state);",
    )
    source = replace(source, "import {StateFields}", "import {StateFields, StateV2}")
    source = replace(source, "epoch < _windowEpoch()", "_version(epoch * 8) < 3")
    source = (
        source[: source.index("    function _finalize")]
        + (HERE / "archive.sol.inc").read_text()
        + "\n"
        + source[source.index("    function _floor") :]
    )
    source = replace(
        source,
        "s) private returns (Ffg.State memory) {\n        Ffg.Ranges",
        "s) private returns (Ffg.State memory, bytes32 votingRoster) {\n        Ffg.Ranges",
    )
    source = replace(
        source,
        "targets[e] = Target",
        "stateAt[e] = headState;\n            targets[e] = Target",
    )
    source = replace(
        source,
        "Ffg.Point memory prior = s.finalized;",
        "Ffg.Point memory prior = s.finalized;\n            Ffg.Point memory oldCurrent = s.current;",
    )
    source = replace(
        source,
        "_finalize(s.finalized);\n        }\n        return s;",
        "votingRoster = _support(e, oldCurrent, s.bits);\n        }\n        return (s, votingRoster);",
    )
    source = replace(
        source,
        """        s = _advance(nextSlot, s);
        NativeRoster.Day storage d = _dayFor(nextSlot);""",
        """        // An advance in this block cannot authorize its own electorate.
        NativeRoster.Day storage d = _dayFor(nextSlot);
        bytes32 votingRoster;
        (s, votingRoster) = _advance(nextSlot, s);""",
    )
    source = replace(
        source,
        "        height = fields.height;",
        """        height = fields.height;
        headState = bytes32(raw[220:252]);
        if (votingRoster != 0) _publish(s, votingRoster);""",
    )
    return source


def rename(source):
    for kind in ("Body", "Evidence", "Relay", "Roster"):
        source = source.replace("Native" + kind, "R20" + kind)
    return source


def put(work, name, data):
    path = work / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode())


def generate(work, clock, tx=True):
    work = Path(work).resolve()
    check(
        not work.exists() and not work.is_relative_to(ROOT),
        "expected new private build outside source",
    )
    work.mkdir()
    for name in SHARED:
        put(work, name, original(name))
    path = Path("research/r20/FinalizedArchive.sol")
    put(work, path, (ROOT / path).read_text())
    for name in ("Body", "Evidence", "Relay", "Roster"):
        code = original(NATIVE / f"Native{name}.sol")
        if name == "Relay":
            code = adapt_relay(code, clock)
        elif name in ("Roster", "Body"):
            code = replace(code, "version > 18", "version > 20").replace(
                "rules 1–18", "rules 1–20"
            )
            if name == "Body" and tx:
                path = Path("research/r20_tx/R20Tx.sol")
                put(work, path, (ROOT / path).read_text())
                code = replace(
                    code,
                    "/// @notice",
                    'import {R20Tx} from "../../../research/r20_tx/R20Tx.sol";\n\n/// @notice',
                )
                code = replace(
                    code,
                    "leaves[i] = _rating",
                    """leaves[i] = ctx.version == 20 && !(item.length >= 181 && bytes4(item[177:]) == 0x07010001)
                        ? R20Tx.leaf(item, ctx.version, ctx.network, txs[i].id, txs[i].signatures)
                        : _rating""",
                )
        put(work, NATIVE / f"R20{name}.sol", rename(code))
    return work


def forge(work, *args):
    subprocess.run(
        ["forge", *args, "--root", str(work), "--offline", "-j", "2"],
        cwd=work,
        check=True,
        stdin=subprocess.DEVNULL,
    )


def external_body(work, pin):
    """Keep creation under EIP-3860 while pinning exact body runtime."""
    name = NATIVE / "R20Body.sol"
    put(
        work,
        name,
        replace(
            (work / name).read_text(),
            "contract R20Body {",
            "contract R20Body {\n    constructor() {}",
        ),
    )
    forge(work, "build", name.as_posix())
    path = work / "work/foundry-out/R20Body.sol/R20Body.json"
    runtime = bytes.fromhex(
        json.loads(path.read_bytes())["deployedBytecode"]["object"][2:]
    )
    check(
        0 < len(runtime) <= 24576 and len(pin) == 32 and any(pin), "bad runtime or pin"
    )
    name = NATIVE / "R20Evidence.sol"
    evidence = (work / name).read_text()
    evidence = replace(
        evidence,
        "R20Body public immutable bodies = new R20Body();",
        f"""R20Body public immutable bodies;

    constructor(address body) {{
        if (body.codehash != 0x{keccak(runtime).hex()}) revert BadBody();
        bodies = R20Body(body);
    }}""",
    )
    put(work, name, evidence)
    name = NATIVE / "R20Relay.sol"
    relay = (work / name).read_text()
    relay = replace(
        relay, "Start memory start) {", "Start memory start, address body) {"
    )
    relay = replace(relay, "new R20Evidence();", "new R20Evidence(body);")
    relay = replace(
        relay,
        "keccak256(abi.encode(start)) != expected",
        f"keccak256(abi.encode(start)) != expected || expected != 0x{pin.hex()}",
    )
    put(work, name, relay)


def build(dest, clock, pin):
    work = generate(dest, clock)
    external_body(work, pin)
    forge(work, "build", "test/r19/native/R20Relay.sol")
    return work / "work/foundry-out"
