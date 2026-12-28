"""Generate and build a bounded modular copy of the registered 1,000-seat SliceLink."""

import json
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.many_link.build import ROOT, SELECTORS, replace
from research.slice_link.build import _adapt, _original

SLICE = "research/thousand_link/"
TARGET = SLICE + "SliceLink.sol"
PIN = "a0d58c7b95a11ea45d0992c43ec3b283c03f270523774b159fe57866905f77fe"
MIB = 1 << 20


def part(text, start, end=None):
    left = text.index(start)
    return text[left:] if end is None else text[left:text.index(end, left)]



def projection(op):
    """Use the original grouped header, weight and raw vote checks."""
    project = part(op, "    function project(")
    project = replace(project, "uint64 weight, bytes memory included)",
                      "uint64 weight, bytes memory included, bytes32 commitment)")
    project = replace(project, "        head = Codec.root(f, c);", """        head = Codec.root(f, c);
        commitment = Slices.commit(f.voters, f.hashes);""")
    project = replace(project, "return (head, weight, new bytes(125));",
                      "return (head, weight, new bytes(125), commitment);")
    return """
contract Projection is Types {
    function outcome(bytes calldata data) external pure returns (FinalizedState memory, bytes32, uint64) {
        Work memory w = abi.decode(data, (Work));
        if (w.history.height != 320) revert BadSequence();
        return (w.selected, w.target, w.support);
    }
    function checkSlice(ThousandDuties duties, bytes32 parent, bytes32 commitment, uint32 count, uint32 start,
                        bytes32[] calldata pages, bytes calldata payload, bytes calldata previous)
        external view returns (uint32 end, uint64 weight) {
        (uint32[] memory indices, bytes[] memory signatures) = Slices.open(commitment, count, start, pages, payload);
        end = start + uint32(signatures.length);
        Work memory w = abi.decode(previous, (Work));
        uint64 duty = w.history.height;
        Ffg.Point memory source = w.ffg.current;
        (, weight) = duties.checkVotes(
            duty, duty + 1, indices, w.seed, parent, source.epoch, source.root, w.target, signatures
        );
    }
    error BadOpening();
    constructor() {}
""" + project


def split(source, op):
    """Create stateless checks, retaining all state changes in the link."""
    shell = part(source, "// SPDX", "/// Local registered")
    shared = part(source, "    error BadStart", "    mapping(bytes32 head => Batch)")
    shared = replace(shared, "uint32 verified;", "uint32 verified;\n        uint64 height;")
    shell += "abstract contract Types {\n" + shared + "}\n\n" + projection(op) + """
interface Origin {
    function prefix() external view returns (BlsWindow);
    function duties() external view returns (ThousandDuties);
    function openings() external view returns (ThousandOpenings);
    function projection() external view returns (Projection);
    function network() external view returns (bytes32);
    function roster() external view returns (bytes32);
    function schedule() external view returns (bytes32);
    function manifest() external view returns (bytes32);
    function latest() external view returns (FinalizedState memory);
}

"""
    start = part(source, "    function _record", "    function _boundary")
    start = replace(start, "function _open(Meta calldata link) private view returns (Work memory w)",
                    """function open(Meta calldata link) external view returns (bytes memory, bytes32, bytes32, bytes32) {
        Work memory w = _open(link);
        return (abi.encode(w), w.head, w.selected.blockRoot, w.target);
    }
    function _open(Meta calldata link) private view returns (Work memory w)""")
    start = replace(start, "        w.selected = _point", """        Origin owner = Origin(msg.sender);
        BlsWindow prefix = owner.prefix();
        ThousandOpenings openings = owner.openings();
        w.selected = _point""")
    start = replace(start, "accepted.blockRoot", "owner.latest().blockRoot")
    fields = part(source, "    function _fields", "    function _point")
    local = replace(fields, "        if (", """        Origin owner = Origin(msg.sender);
        bytes32 network = owner.network();
        bytes32 schedule = owner.schedule();
        bytes32 roster = owner.roster();
        if (""")
    start = replace(start, fields, local)
    start = replace(start, "ancestor.network = network;", "ancestor.network = Origin(msg.sender).network();")
    shell += "contract StartCheck is Types {\n    constructor() {}\n" + start + "}\n"
    frame = part(source, "        uint64 slot = w.history.height", "        staged[w.head] = w;")
    frame = replace(frame, "(w.head, expected, w.seen) =", "(w.head, expected, w.seen, commitment) =")
    frame = replace(frame, "openings.project(", "owner.projection().project(")
    frame = replace(frame, "w.head == 0 || staged[w.head].history.height != 0", "w.head == 0")
    frame = replace(frame, "        uint64 beforeWeight;", "")
    frame = replace(frame, "        uint64 expected;", "")
    shell += """
contract FrameCheck is Types {
    constructor() {}
""" + local + part(source, "    function _boundary", "    modifier live") + """
    function validate(bytes32 parent, Codec.Frame calldata f, bytes calldata previous)
        external view returns (bytes memory, bytes32, bytes32, bytes32, uint64 beforeWeight, uint64 expected, bytes32 commitment)
    {
        Origin owner = Origin(msg.sender);
        BlsWindow prefix = owner.prefix();
        Work memory w = abi.decode(previous, (Work));
        if (w.head != parent) revert BadSequence();
        ThousandDuties duties = owner.duties();
        ThousandOpenings openings = owner.openings();
        bytes32 manifest = owner.manifest();
""" + frame + """
        return (abi.encode(w), w.head, w.selected.blockRoot, w.target, beforeWeight, expected, commitment);
    }
}
"""
    link = part(source, "/// Local registered", "    error BadStart").replace("is IStateBridge", "is IStateBridge, Types")
    link += part(source, "    mapping(bytes32 head => Batch)", "    constructor(")
    link += """
    Projection public immutable projection;
    StartCheck public immutable startCheck;
    FrameCheck public immutable frameCheck;

    constructor(ThousandDuties d, bytes32 pin, Wire.Prior memory initial,
        ThousandOpenings decoder, Projection project, StartCheck beginCheck, FrameCheck stepCheck) {
        if (address(decoder).codehash != keccak256(type(ThousandOpenings).runtimeCode)
            || address(project).codehash != keccak256(type(Projection).runtimeCode)
            || address(beginCheck).codehash != keccak256(type(StartCheck).runtimeCode)
            || address(stepCheck).codehash != keccak256(type(FrameCheck).runtimeCode)) revert BadStart();
        openings = decoder;
        projection = project;
        startCheck = beginCheck;
        frameCheck = stepCheck;
"""
    link += part(source, "        BlsWindow window =", "    function _fields")
    link = replace(link, "d.opened() != 10", "d.opened() != 25")
    link = replace(link, "        openings = new ThousandOpenings();", "")

    # Store the authenticated work as one ABI string. No caller supplies a
    # continuation and a reused head cannot replace an existing branch.
    link += part(source, "    modifier live()", "        Work memory w = _open(link);")
    link = replace(link, "mapping(bytes32 head => Work)", "mapping(bytes32 head => bytes)")
    link = replace(link, "height = staged[head].history.height;", "height = batches[head].height;")
    link += """
        (bytes memory raw, bytes32 head, bytes32 selected, bytes32 target) = startCheck.open(link);
        if (batches[head].height != 0 || head == 0) revert BadSequence();
        staged[head] = raw;
        batches[head].height = 311;
        emit Staged(head, 311, selected, target);
        return head;
    }

    function openFrame(bytes32 parent, Codec.Frame calldata f) external live returns (bytes32) {
        Batch storage previous = batches[parent];
        if (previous.height < 311 || previous.height >= 320 || previous.verified != previous.count) revert BadSequence();
        (bytes memory raw, bytes32 head, bytes32 selected, bytes32 target, uint64 beforeWeight, uint64 expected,
            bytes32 commitment) = frameCheck.validate(parent, f, staged[parent]);
        Batch storage b = batches[head];
        if (b.height != 0) revert BadSequence();
        staged[head] = raw;
        b.height = previous.height + 1;
""" + part(source, "        b.parent = parent;", "        emit Staged(w.head, slot")
    link = replace(link, "b.commitment = Slices.commit(f.voters, f.hashes);", "b.commitment = commitment;")
    link += """        emit Staged(head, b.height, selected, target);
        return head;
    }

""" + part(source, "    /// A replacement relay", "        (uint32[] memory indices")
    link += """

        uint64 weight;
        (end, weight) = projection.checkSlice(duties, b.parent, b.commitment, b.count, start, pages, payload,
            staged[b.parent]);
        b.checkedWeight += weight;
""" + part(source, "        b.verified = end;", "            Work storage w = staged[head];")
    link += """
            if (b.height == 320) {
                (FinalizedState memory result, bytes32 target, uint64 support) = projection.outcome(staged[head]);
                accepted = result;
                emit Endorsed(accepted.blockRoot, target, support, b.endorsing);
""" + part(source, "                emit Advanced(")
    op = part(op, "// SPDX", "    function project(") + "}\n"
    op = replace(op, "contract ThousandOpenings is ShsOpenings {", """contract ThousandOpenings is ShsOpenings {
    constructor() {}""")
    return shell + link, op


def budget(base, extra):
    check(shutil.disk_usage(base).free > 19 * (1 << 30) + extra, "free disk guard")
    check(sum(p.stat().st_size for p in base.rglob("*") if p.is_file()) + extra < 90 * MIB, "build cap")


def build(work):
    dest = Path(work).resolve()
    check(not dest.exists() and not dest.is_relative_to(ROOT), "use a fresh external build folder")
    budget(dest.parent, 12 * MIB)
    _original(dest)
    helpers = dest / "research/slice_link"
    helpers.mkdir()
    slices = (ROOT / "research/slice_link/Slices.sol").read_bytes()
    check(sha256(slices).hexdigest() == "c726b3bb94960ac3789ddd35678b67ab2a0900f6e6a69f85af8bd91fa4bf77b0",
          "unexpected slice codec")
    (helpers / "Slices.sol").write_bytes(slices)
    original = dest / TARGET
    original.write_text(_adapt(original.with_name("ThousandLink.sol").read_text(), "ThousandLink", 1000),
                        newline="\n")
    subprocess.run(["forge", "fmt", str(original)], cwd=dest, stdin=subprocess.DEVNULL, check=True)
    check(sha256(original.read_bytes()).hexdigest() == PIN, "wrong direct source")
    opening = dest / SLICE / "ThousandOpenings.sol"
    source, op = split(original.read_text(), opening.read_text())
    original.write_text(source, newline="\n")
    opening.write_text(op, newline="\n")
    subprocess.run(["forge", "fmt", str(original), str(opening)], cwd=dest, stdin=subprocess.DEVNULL, check=True)
    subprocess.run(["forge", "build", "--offline", "--no-cache", "--optimizer-runs", "1", "-j", "2", str(original)],
                   cwd=dest, stdin=subprocess.DEVNULL, check=True)
    out = dest / "work/foundry-out"
    builds = {}
    for name in ("ThousandOpenings", "Projection", "StartCheck", "FrameCheck", "SliceLink"):
        item = out / ("ThousandOpenings.sol" if name == "ThousandOpenings" else "SliceLink.sol") / (name + ".json")
        data = json.loads(item.read_bytes())
        if item.parent.name != name + ".sol":
            place = out / (name + ".sol")
            place.mkdir()
            shutil.copyfile(item, place / item.name)
        init, code = [bytes.fromhex(data[k]["object"][2:]) for k in ("bytecode", "deployedBytecode")]
        check(len(init) + (768 if name == "SliceLink" else 0) <= 49152, "init size")
        builds[name] = dict(init=len(init), runtime=len(code), runtimeSha256=sha256(code).hexdigest(),
                            assetSha256=sha256(item.read_bytes()).hexdigest())
        print(name, len(init), len(code), flush=True)
    (dest / "sizes.json").write_text(json.dumps(builds, indent=2))
    expected = dict(SELECTORS, votes="ca0420db")
    actual = {k.split("(")[0]: v for k, v in data["methodIdentifiers"].items()}
    check(expected.items() <= actual.items(), "changed selectors")
    check(all(row["runtime"] <= 9500 for row in builds.values()), "module budget")
    budget(dest.parent, MIB)
    return out


if __name__ == "__main__":
    build(sys.argv[1])
