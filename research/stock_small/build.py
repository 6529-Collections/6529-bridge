"""Generate a size-bounded local variant of the two pinned stock verifiers."""

import json
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import replace
from research.small_link.build import part
from research.stock_link import build as baseline
from research.stock_link.build import DELAY, HELPER_HASH, HERE

MODULE_PIN = "7c1bc7b71cd688ee0de5e92bf56a453c0288c80971ac344500ef4de82d90090a"
EVIDENCE = "test/r19/native/NativeEvidence.sol"
MODULES = (
    "NativeBody",
    "Signatures",
    "NativeEvidence",
    "ListCheck",
    "PriorCheck",
    "FrameCheck",
    "Suffix",
    "Pipeline",
)
MIB = 1 << 20
SIZES = {
    "y": "5a560bf08131ba122737c18da8c4f312321f1fb9a737e014f2cc39ae7d372dd6",
    "z": "e64182e2e7a2f6bea852280ae70b3c0f87ddf4a9398153630249f5711feaec5a",
}


def budget(path):
    check(shutil.disk_usage(path).free > (19 << 30) + 15 * MIB, "volume guard")
    check(
        sum(p.stat().st_size for p in path.rglob("*") if p.is_file()) < 105 * MIB,
        "output guard",
    )


def evidence(src):
    src = replace(src, "    NativeBody public immutable bodies = new NativeBody();", "")
    src = replace(
        src,
        "bytes32 oldMix, bytes calldata key)",
        "bytes32 oldMix, bytes calldata key, Signatures sig, NativeBody bodies)",
    )
    src = replace(
        src, "bytes[] calldata committee", "bytes[] calldata committee, Signatures sig"
    )
    check(src.count("CheckpointBls.verify(") == 3, "signature checks")
    return (
        src.replace("CheckpointBls.verify(", "sig.verify(")
        + """
contract Signatures {
    function verify(bytes32 digest, bytes calldata keys, bytes calldata compressed, bytes calldata point) external view {
        CheckpointBls.verify(digest, keys, compressed, point);
    }
}
"""
    )


def types(src):
    return (
        part(src, "// SPDX", "/// Isolated")
        + """
import {Signatures} from "../native/NativeEvidence.sol";
import {NativeBody} from "../native/NativeBody.sol";

abstract contract Types {
"""
        + part(
            src, "    using NativeRoster", "    bytes32 private constant GENESIS"
        ).replace("private constant T0", "internal constant T0")
        + """
    struct Result {
        FinalizedState selected;
        uint32 day;
        uint64 t;
        bytes32[] ids;
        bytes32[6] observations;
        Support support;
    }

    struct Support {
        bytes32 target;
        uint64 weight;
        uint64 step;
        uint32 participants;
    }

    struct History {
        bytes32 root;
        bytes32[] ids;
    }
"""
        + part(src, "    function _day", "    function _fields").replace(
            "private pure", "internal pure"
        )
        + """
}

contract ListCheck is Types {
    using NativeRoster for NativeRoster.Day;
    function load(uint32 day, bytes32 root, NativeRoster.Entry[] calldata entries)
        external view returns (NativeRoster.Day memory d) {
        d.install(day, root, entries);
    }
    function proposer(bytes calldata roster, bytes32 network, uint64 slot, bytes32 seed, bytes32 id, uint256 eligible,
                      uint32 version, uint64 oldest) external view {
        NativeRoster.Day memory d = abi.decode(roster, (NativeRoster.Day));
        d.proposer(network, slot, seed, id, eligible, version, oldest);
    }
}
"""
    )


def prior(src):
    code = part(src, "    function _bound(", "    function _vote(")
    code = replace(
        code,
        "function _map(uint32 day",
        "function _map(DelayedClock owner, uint32 today, uint32 day",
    )
    code = replace(
        code,
        "History storage old = rosters[day];",
        "History memory old = day == today ? History(d.root, d.ids) : owner.history(day);",
    )
    code = replace(code, "authorized[day]", "owner.authorized(day)")
    code = replace(
        code,
        "function _participation(Work memory w",
        "function check(DelayedClock owner, Work memory w",
    )
    code = replace(
        code,
        "NativeRoster.Day memory d) private {",
        "NativeRoster.Day memory d) external view returns (uint32[3] memory, bytes32[6] memory fresh) {",
    )
    code = replace(
        code, "if (w.t < 720) return;", "if (w.t < 720) return (w.eligible, fresh);"
    )
    code = replace(
        code, "bytes32 prior = observed[e];", "bytes32 prior = owner.observed(e);"
    )
    code = replace(
        code,
        "if (prior == 0) observed[e] = observation;",
        "if (prior == 0) fresh[i] = observation;",
    )
    code = replace(code, "_map(_day(e * 8)", "_map(owner, w.day, _day(e * 8)")
    return (
        "contract PriorCheck is Types {\n"
        + code.rstrip()[:-1]
        + "return (w.eligible, fresh);\n}\n}\n"
    )


def frame(src):
    code = part(src, "    function _vote(", "    function _transition(")
    code = replace(
        code,
        "function _vote(Work memory",
        "function _vote(DelayedClock owner, Work memory",
    )
    code = replace(
        code,
        "uint32[] memory positions",
        "bytes32 network = owner.network();\n        uint32[] memory positions",
    )
    code = replace(
        code,
        "verifier.voteEvidence(item, point, network, d.root, keys)",
        "owner.verifier().voteEvidence(item, point, network, d.root, keys, owner.signatures())",
    )
    code = replace(
        code,
        "function _signed(Work memory w, NativeRoster.Day memory d, NativeEvidence.Frame calldata frame) private view {",
        """function check(DelayedClock owner, Work memory w, bytes calldata roster, NativeEvidence.Frame calldata frame)
                        external view returns (Work memory) {
        NativeRoster.Day memory d = abi.decode(roster, (NativeRoster.Day));
        bytes32 network = owner.network();""",
    )
    code = replace(code, "_fields(s, w.slot);", "owner.fields(s, w.slot);")
    code = replace(
        code,
        "d.proposer(network, w.slot,",
        "owner.lists().proposer(roster, network, w.slot,",
    )
    code = replace(
        code,
        "verifier.blockEvidence(frame, w.tip, w.mix, d.key(id))",
        "owner.verifier().blockEvidence(frame, w.tip, w.mix, d.key(id), owner.signatures(), owner.bodies())",
    )
    code = replace(code, "_vote(w, d,", "_vote(owner, w, d,")
    code = replace(
        code, "w.height = s.height;", "w.height = s.height;\n        return w;"
    )
    return (
        "contract FrameCheck is Types {\n using NativeRoster for NativeRoster.Day;\n"
        + code
        + "}\n"
    )


def suffix(src):
    code = part(src, "    function _transition(", "    function prepare(")
    code = replace(
        code,
        "NativeRoster.Day memory d) private {",
        "Ffg.Weights memory weights, Support memory report) private view {",
    )
    code = replace(
        code, "Ffg.Weights memory weights = Ffg.Weights(d.w, d.x, d.f, true);", ""
    )
    code = replace(
        code,
        "emit Endorsed(w.t, w.target, eligible, completed + 1, votes.seen);",
        "report.weight = eligible; report.step = completed + 1; report.participants = votes.seen;",
    )
    code = replace(
        code,
        "function _suffix(Work memory w, NativeRoster.Day memory d, Link calldata link, FinalizedState memory e) private {",
        """function check(DelayedClock owner, Work memory w, bytes calldata roster, Ffg.Weights memory weights,
                   Link calldata link, FinalizedState memory e) external view returns(Support memory report) {""",
    )
    code = replace(code, "_transition(w, d);", "_transition(w, weights, report);")
    code = replace(
        code,
        "_signed(w, d, frame);",
        "w = owner.frames().check(owner, w, roster, frame);",
    )
    code = replace(code, "openings.realized", "owner.openings().realized")
    code = replace(
        code,
        "emit Realized(e.epoch, e.blockRoot, w.t, w.tip);",
        "report.target = w.tip;",
    )
    return "contract Suffix is Types {\n" + code + "}\n"


def pipeline(src):
    core = part(
        src, "        e = _point(link.selected);", "        _suffix(w, d, link, e);"
    )
    core = core.replace("_point(", "owner.point(")
    core = replace(core, "authorized[w.day + 1]", "owner.authorized(w.day + 1)")
    core = replace(
        core,
        "Authority storage prior = origin[w.day];",
        "(bytes32 priorRoot, uint64 priorHeight, uint64 priorEpoch) = owner.origin(w.day);",
    )
    core = (
        core.replace("prior.blockRoot", "priorRoot")
        .replace("prior.height", "priorHeight")
        .replace("prior.epoch", "priorEpoch")
    )
    core = replace(
        core,
        "_list(w.day, e.rosterRoot, link.current);",
        "owner.lists().load(w.day, e.rosterRoot, link.current);",
    )
    core = replace(
        core,
        "        NativeRoster.Day memory d =",
        """        if (e.rosterRoot == 0 || owner.authorized(w.day) != e.rosterRoot) revert BadRoster();
        NativeRoster.Day memory d =""",
    )
    core = replace(core, "openings.base(", "owner.openings().base(")
    core = replace(
        core,
        "_participation(w, b, d);",
        "(w.eligible, out.observations) = owner.priorCheck().check(owner, w, b, d);",
    )
    return (
        """
contract Pipeline is Types {
    function verify(bool stage, Link calldata link) external view returns (Result memory out) {
        DelayedClock owner = DelayedClock(msg.sender);
        FinalizedState memory accepted = owner.latest();
        FinalizedState memory e;
"""
        + core
        + """
        out.day = w.day;
        out.t = w.t;
        out.ids = d.ids;
        out.selected = e;
        out.support = owner.suffix().check(owner, w, abi.encode(d), Ffg.Weights(d.w, d.x, d.f, true), link, e);
    }
}
"""
    )


def controller(src, pin):
    core = part(src, "    bytes32 private constant GENESIS", "    function _day")
    core = replace(core, part(core, "    struct History", "    struct Authority"), "")
    core = replace(core, "private observed;", "public observed;")
    core = replace(
        core,
        "    constructor(CompactLink.Start memory start, DelayOpenings helper) {",
        """
    NativeBody public immutable bodies;
    Signatures public immutable signatures;
    ListCheck public immutable lists;
    PriorCheck public immutable priorCheck;
    FrameCheck public immutable frames;
    Suffix public immutable suffix;
    Pipeline public immutable pipeline;

    function history(uint32 day) external view returns (History memory) {
        return rosters[day];
    }

    constructor(CompactLink.Start memory start, DelayOpenings helper, address[8] memory modules) {
        bytes32[8] memory digests;
        for (uint256 i; i < 8; ++i) digests[i] = modules[i].codehash;
        if (keccak256(abi.encode(digests)) != 0x"""
        + pin
        + """) revert BadBootstrap();
        bodies = NativeBody(modules[0]);
        signatures = Signatures(modules[1]);
        lists = ListCheck(modules[3]);
        priorCheck = PriorCheck(modules[4]);
        frames = FrameCheck(modules[5]);
        suffix = Suffix(modules[6]);
        pipeline = Pipeline(modules[7]);""",
    )
    core = replace(core, "new NativeEvidence()", "NativeEvidence(modules[2])")
    core += part(src, "    function _fields(", "    function _list(")
    core = replace(
        core,
        "function _point(CompactLink.Point calldata p) private",
        "function point(CompactLink.Point calldata p) external",
    )
    core += """
    function fields(StateFields calldata s, uint64 slot) external view {
        _fields(s, slot);
    }

"""
    core += part(src, "    function prepare(", "        e = _point(link.selected);")
    core += """
        (bool valid, bytes memory raw) = address(pipeline).staticcall(msg.data);
        if (!valid) assembly ("memory-safe") { revert(add(raw,32), mload(raw)) }
        Result memory outcome = abi.decode(raw, (Result));
        e = outcome.selected;
        uint32 day = outcome.day;
        History storage old = rosters[day];
        if (old.root == 0) {
            old.root = e.rosterRoot;
            old.ids = outcome.ids;
        } else if (old.root != e.rosterRoot) revert BadRoster();
        for (uint64 i; i < 6; ++i) {
            if (outcome.observations[i] != 0) observed[outcome.t - 7 + i] = outcome.observations[i];
        }
        emit Realized(e.epoch, e.blockRoot, outcome.t, outcome.support.target);
        emit Endorsed(outcome.t, outcome.support.target, outcome.support.weight,
                      outcome.support.step, outcome.support.participants);
        bytes32 next = link.selected.state.nextRosterRoot;
"""
    core += part(src, "        if (next != 0) {").replace("w.day", "day")
    return "contract DelayedClock is IStateBridge, Types {\n" + core


def clock(src, pin):
    return (
        types(src)
        + prior(src)
        + frame(src)
        + suffix(src)
        + pipeline(src)
        + controller(src, pin)
    )


def compile_tree(work):
    subprocess.run(
        ["forge", "build", "--offline", "--no-cache", "-j", "2", DELAY],
        cwd=work,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    out = work / "work/foundry-out"
    rows = {}
    for name in (*MODULES, "DelayOpenings", "DelayedClock"):
        unit = {
            "Signatures": "NativeEvidence",
            "NativeEvidence": "NativeEvidence",
            "NativeBody": "NativeBody",
            "DelayOpenings": "DelayOpenings",
        }.get(name, "DelayedClock")
        path = out / (unit + ".sol") / (name + ".json")
        data = json.loads(path.read_bytes())
        init, runtime = [
            bytes.fromhex(data[k]["object"][2:])
            for k in ("bytecode", "deployedBytecode")
        ]
        if name in MODULES:
            check(
                not data["storageLayout"]["storage"]
                and not data["deployedBytecode"].get("immutableReferences"),
                "stateful helper " + name,
            )
        rows[name] = {
            "unit": unit,
            "init": len(init),
            "runtime": len(runtime),
            "creation": keccak(init).hex(),
            "hash": keccak(runtime).hex(),
        }
        print(name, len(init), len(runtime), flush=True)
    pin = keccak(
        encode(["bytes32[8]"], [[bytes.fromhex(rows[k]["hash"]) for k in MODULES]])
    ).hex()
    print("Module pin", pin)
    # Canonicalize the manifest to the byte layout used in the recorded Windows trial.
    (work / "sizes.json").write_text(
        json.dumps(rows, indent=2), encoding="utf-8", newline="\r\n"
    )
    check(rows["DelayOpenings"]["hash"] == HELPER_HASH, "opening hash")
    return rows, pin


def build(work, profile, pin):
    work = work.resolve()
    check(profile in SIZES and pin == MODULE_PIN, "unrecognized build")
    budget(work.parent)
    baseline.derive(work, profile=profile)
    pins = json.loads((HERE / "build.json").read_bytes())["sources"]
    if profile == "z":
        pins[DELAY] = json.loads((HERE / "build-z.json").read_bytes())["sourceSha256"]
    for name, digest in pins.items():
        check(sha256((work / name).read_bytes()).hexdigest() == digest, name)
    roster = (work / baseline.ROSTER).read_text()
    roster = replace(
        roster,
        "Entry[] calldata entries) internal {",
        "Entry[] calldata entries) internal view {",
    )
    for name, derived in [
        (baseline.ROSTER, roster),
        (EVIDENCE, evidence((work / EVIDENCE).read_text())),
        (DELAY, clock((work / DELAY).read_text(), pin)),
    ]:
        (work / name).write_text(derived, newline="\n")
    for flags in ([], ["--check"]):
        subprocess.run(
            ["forge", "fmt", *flags, DELAY, EVIDENCE],
            cwd=work,
            check=True,
            stdin=subprocess.DEVNULL,
        )
    rows, actual = compile_tree(work)
    check(pin == actual, "module pin differs")
    check(
        sha256((work / "sizes.json").read_bytes()).hexdigest() == SIZES[profile],
        "creation pins",
    )
    check(rows["DelayedClock"]["runtime"] <= 7800, "controller too large")
    check(all(rows[name]["runtime"] < 9800 for name in MODULES), "module too large")
    budget(work.parent)


if __name__ == "__main__":
    build(Path(sys.argv[1]), sys.argv[2], MODULE_PIN)
