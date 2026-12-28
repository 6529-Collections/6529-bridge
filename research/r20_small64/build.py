"""Transform the two sealed V26 source trees. Never edit a source archive."""

import json
import os
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import rlp
from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import replace
from tools.r19.certified_standing import DEPLOYER

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FINAL = Path(os.environ.get("R20_LAB_ROOT", ROOT.parent / "finality")).resolve()
BASE = FINAL / "r20-fast64/fresh01"
WORK = Path(os.environ.get("R20_V27_OUTPUT", FINAL / "r20-small64")).resolve()
PIN = "8d70927615f04d8bca6f6a5fc94f0b2e429a761d5785c14b68061db8526e4aef"
C = "test/r19/compact/R20Medium.sol"
N = "test/r19/native/"
P = "research/r20_reuse/PairPermit.sol"
MODULES = (
    "R20Body",
    "R20Proofs",
    "PairPermit",
    "SigGate",
    "TxGate",
    "R20Evidence",
    "Tables",
    "Sign",
    "Window",
    "Checks",
)
ADDRESSES = {
    name: 'address(bytes20(hex"' + keccak(rlp.encode([DEPLOYER, i]))[-20:].hex() + '"))'
    for i, name in enumerate((*MODULES, "R20Medium"))
}


def reserve():
    check(shutil.disk_usage(WORK).free > 19.75 * (1 << 30), "free space")
    check(
        sum(
            p.stat().st_size
            for root in (HERE, WORK)
            for p in root.rglob("*")
            if p.is_file()
        )
        < 108 << 20,
        "output size",
    )


def load(path, pin):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == pin, str(path))
    return data


def part(s, a, b=None):
    start = s.index(a)
    return s[start : s.index(b, start) if b else None]


def body(s):
    s = replace(s, "R20Tx.leaf(", "TxGate(" + ADDRESSES["TxGate"] + ").leaf(")
    s = replace(
        s,
        "external\n        pure\n        returns (bytes[] memory votes)",
        "external\n        view\n        returns (bytes[] memory votes)",
    )
    return (
        s
        + """
contract TxGate {
    constructor() {}
    function leaf(bytes calldata item, uint32 version, bytes32 network, bytes32 id, bytes calldata signatures)
        external pure returns(bytes32) {
        return R20Tx.leaf(item,version,network,id,signatures);
    }
}
"""
    )


def evidence(s):
    s = replace(
        s,
        part(s, "    R20Body public immutable", "    function _root("),
        "    R20Body public constant bodies = R20Body("
        + ADDRESSES["R20Body"]
        + ");\n    constructor() {}\n",
    )
    check(s.count("CheckpointBls.verify(") == 3, "signature call count")
    return (
        s.replace(
            "CheckpointBls.verify(", "SigGate(" + ADDRESSES["SigGate"] + ").verify("
        )
        + """
contract SigGate {
    constructor() {}
    function verify(bytes32 digest,bytes calldata keys,bytes calldata signature,bytes calldata point) external view {
        CheckpointBls.verify(digest,keys,signature,point);
    }
}
"""
    )


def roster(s):
    s = replace(s, "        bytes32[] accounts;", "        address[2] pages;")
    s = replace(
        s, "        bytes32[] ids;\n        mapping(bytes32 => bytes) keys;", ""
    )
    s = replace(
        s,
        "Entry[] calldata entries) internal {",
        "Entry[] calldata entries, mapping(bytes32=>address) storage staged) internal {",
    )
    s = replace(s, "d.ids.length", "d.weights.length")
    s = replace(
        s,
        "        bytes memory order =",
        "        bytes[2] memory content;\n        bytes memory order =",
    )
    s = replace(s, "            d.accounts.push(e.account);", "")
    s = replace(
        s,
        """            d.ids.push(e.keyId);
            d.keys[e.keyId] = CheckpointBls.key(e.pubkey, e.uncompressed);""",
        """            bytes memory point = CheckpointBls.key(e.pubkey, e.uncompressed);
            uint256 page = i / 32;
            content[page] = bytes.concat(content[page],e.keyId,e.account,point);""",
    )
    s = replace(
        s,
        "        d.root = trustedRoot;",
        """
        for (uint256 i; i < 2 && i*32 < entries.length; i++) {
            bytes32 digest = keccak256(bytes.concat(hex"00",content[i]));
            address page = staged[digest];
            if (page == address(0) || page.codehash != digest) revert MissingPage();
            d.pages[i] = page;
        }
        d.root = trustedRoot;""",
    )
    s = s.replace("prior.ids.length", "prior.weights.length").replace(
        "current.ids.length", "current.weights.length"
    )
    for old, new in [
        ("prior.ids[i]", "idAt(prior,i)"),
        ("current.ids[j]", "idAt(current,j)"),
        ("identities.ids[primary]", "idAt(identities,primary)"),
        (
            "identities.ids[pick(d, mask, b % weight, false)]",
            "idAt(identities,pick(d, mask, b % weight, false))",
        ),
        ("identities.accounts[primary]", "accountAt(identities,primary)"),
        ("identities.accounts[i]", "accountAt(identities,i)"),
    ]:
        s = replace(s, old, new)
    return (
        s.rstrip()[:-1]
        + """
    error MissingPage();
    function column(Day storage d,uint256 i,uint256 offset) private view returns(bytes32 value) {
        if (i>=d.weights.length) revert WrongRoster();
        address page = d.pages[i/32];
        uint256 pos = 1 + 192*(i%32) + offset;
        assembly ("memory-safe") { extcodecopy(page,0,pos,32) value := mload(0) }
    }
    function idAt(Day storage d,uint256 i) internal view returns(bytes32) {return column(d,i,0);}
    function accountAt(Day storage d,uint256 i) internal view returns(bytes32) {return column(d,i,32);}
    function keyAt(Day storage d,uint256 i) internal view returns(bytes memory point) {
        if (i>=d.weights.length) revert WrongRoster();
        address page = d.pages[i/32];
        uint256 pos = 65 + 192*(i%32);
        point = new bytes(128);
        assembly ("memory-safe") { extcodecopy(page,add(point,32),pos,128) }
    }
    function keyOf(Day storage d,bytes32 id) internal view returns(bytes memory) {
        for (uint256 i; i<d.weights.length; i++) if(idAt(d,i)==id) return keyAt(d,i);
        revert WrongRoster();
    }
}
"""
    )


def make(s, pin):
    p = lambda a, b=None: part(s, "    " + a, "    " + b if b else None)
    addr = ADDRESSES
    base = (
        part(s, "// SPDX", "/// Experimental")
        + """
contract Inert {
    constructor(bytes memory payload) {
        bytes memory runtime = bytes.concat(hex"00",payload);
        assembly ("memory-safe") {return(add(runtime,32),mload(runtime))}
    }
}

abstract contract Format is FinalizedArchive {
    event Advanced(bytes32 indexed blockRoot, uint64 indexed height, bytes32 stateRoot, uint64 nativeTimeMs);
"""
    )
    base += (
        p("using R20Roster", "bytes32 public immutable")
        + """
    bytes32 public override bootstrap;
    bytes32 public network;
    R20Evidence public constant verifier = R20Evidence("""
        + addr["R20Evidence"]
        + """);
    R20Proofs public constant openings = R20Proofs("""
        + addr["R20Proofs"]
        + """);
    PairPermit public constant permit = PairPermit("""
        + addr["PairPermit"]
        + """);
    address internal constant HOST = """
        + addr["R20Medium"]
        + """;
"""
    )
    base += p("bytes32[20] public schedule", "/// This verifier").replace(
        "private observed", "internal observed"
    )
    base += p("event Reused", "/// Read a key")
    base += p("function _source", "function identities").replace(
        "private view", "internal view"
    )
    base += p("function _slotMs", "function _fields")
    base += p("function _fields", "function _record")
    base += p("event Supported", "function _link")
    base += """
    uint64 public supportedSlot;
    mapping(bytes32=>address) internal staged;
    modifier inHost() { if(address(this)!=HOST) revert BadBootstrap(); _; }
    modifier onLink() { if(address(this)!=HOST || msg.sender!=HOST) revert BadSequence(); _; }
"""
    record = p("function _record", "function _authorize").replace(
        "private view", "internal view"
    )
    record = replace(record, "            26\n", "            27\n")
    base += record
    base += (
        """
    function _result(bool ok, bytes memory result) internal pure returns(bytes memory) {
        if (!ok) assembly ("memory-safe") {revert(add(result,32),mload(result))}
        return result;
    }
    function _tables(bytes memory message) internal {
        (bool ok,bytes memory result) = """
        + addr["Tables"]
        + """.delegatecall(message);
        _result(ok,result);
    }
}
"""
    )
    tables = "contract Tables is Format {\n    using R20Roster for R20Roster.Day;\n    constructor() {}\n"
    tables += p("function reuse", "function latest").replace(
        " external {", " external inHost {"
    )
    tables += p("function install", "function _installWindow").replace(
        " external {", " external inHost {"
    )
    tables = (
        replace(
            tables,
            "d.install(day, trusted, supplied)",
            "d.install(day, trusted, supplied, staged)",
        )
        + """
    function ensure(uint32 day,R20Roster.Entry[] calldata entries) external onLink {
        _list(day,entries);
    }
}
"""
    )
    sign = "contract Sign is Format {\n    using R20Roster for R20Roster.Day;\n    constructor() {}\n"
    sign += p("function _vote", "function _finish")
    sign = replace(
        sign,
        "_source(d).keys[_source(d).ids[indices[j]]]",
        "_source(d).keyAt(indices[j])",
    )
    sign = replace(sign, "_source(actors).keys[id]", "_source(actors).keyOf(id)")
    sign = replace(
        sign,
        """function _signed(Work memory w, R20Evidence.Frame calldata frame, uint64 next, R20Roster.Day storage voters)
        private
        view
    {""",
        """function frameStep(Work memory w, R20Evidence.Frame calldata frame, uint64 next, uint32 day)
        external view onLink returns (Work memory) {
        R20Roster.Day storage voters = rosters[day];""",
    )
    sign = (
        replace(
            sign, "        w.slot = next;", "        w.slot = next;\n        return w;"
        )
        + "}\n"
    )
    window = "contract Window is Format {\n    using R20Roster for R20Roster.Day;\n    constructor() {}\n"
    window += p("function _installWindow", "function _vote")
    window += p("function _finish", "function _parent")
    window += p("function _initialVoteSet", "function _endorse")
    window += """
    function start(Work memory w,uint32 day,uint64 epoch, bytes32 root) external onLink returns(Work memory) {
        R20Roster.Day storage d = rosters[day];
        w.target = w.base.target;
        _initialVoteSet(w.base,d);
        _installWindow(w,d);
        _finish(w,d,epoch,root);
        return w;
    }
}
"""
    engine = (
        """contract Checks is Format {
    constructor() {}
    function _signed(Work memory w,R20Evidence.Frame calldata frame,uint64 next,uint32 day)
          internal returns (Work memory) {
        (bool ok,bytes memory result) = """
        + addr["Sign"]
        + """.delegatecall(
             abi.encodeCall(Sign.frameStep,(w,frame,next,day)));
        return abi.decode(_result(ok,result),(Work));
    }
    function _start(Work memory w,uint32 day,FinalizedState memory e) internal returns (Work memory) {
        (bool ok,bytes memory result) = """
        + addr["Window"]
        + """.delegatecall(
             abi.encodeCall(Window.start,(w,day,e.epoch,e.blockRoot)));
        return abi.decode(_result(ok,result),(Work));
    }
"""
    )
    engine += p("function _parent", "function _initialVoteSet")

    engine += p("function _link", "function advance")
    engine = replace(
        engine,
        "R20Roster.Day storage d = _list(day, link.current);",
        """
        R20Roster.Day storage d = rosters[day];
        if (d.root == 0) _tables(abi.encodeCall(Tables.ensure, (day,link.current)));
        else if (link.current.length != 0 || d.root != authorized[day]) revert BadRoster();""",
    )
    first = p("    // Reconstruct T", "uint64 public supportedSlot").rstrip()[:-1]
    first = replace(
        first,
        "_signed(w, link.suffix[0], w.endorsedEpoch * 8, d);",
        "w = _signed(w, link.suffix[0], w.endorsedEpoch * 8, day);",
    )
    engine = replace(
        engine,
        "        _endorse(w, link, d, e);",
        "        w = _start(w,day,e);\n" + first.rstrip(),
    )
    engine = replace(
        engine,
        "_signed(w, link.suffix[i], w.slot + 1, d);",
        "w = _signed(w,link.suffix[i],w.slot+1,day);",
    )
    engine += p("function verify").replace("external virtual", "external onLink")
    signed = part(sign, "        actors.proposer(", "        bytes[] memory items;")
    wcheck = (
        signed.replace("_source(actors)", "_source(actors)")
        .replace("s.epoch == w.endorsedEpoch ? w.base.seed : w.base.nextSeed", "seed")
        .replace("w.eligible, w.eligibleWeight", "eligible, eligibleWeight")
        .replace("s.ruleVersion", "ruleVersion")
        .replace("w.base.ffg.oldestEpoch", "oldestEpoch")
    )
    window = (
        window.rstrip()[:-1]
        + """
    function select(uint64 next, bytes32 seed,bytes32 id,uint256 eligible,uint64 eligibleWeight,
                    uint32 ruleVersion,uint64 oldestEpoch) external view onLink {
        R20Roster.Day storage actors = rosters[_day(next)];
"""
        + wcheck
        + "}\n}\n"
    )
    sign = replace(
        sign,
        signed,
        """
        (bool ok,bytes memory result) = """
        + addr["Window"]
        + """.delegatecall(
          abi.encodeCall(Window.select,(next,s.epoch==w.endorsedEpoch?w.base.seed:w.base.nextSeed,
             id,w.eligible,w.eligibleWeight,s.ruleVersion,w.base.ffg.oldestEpoch)));
        _result(ok,result);
""",
    )
    sign = replace(sign, "external view onLink", "external onLink")
    engine = replace(
        engine,
        "        _remember(Observation(e, w.epoch * 8, w.slot, d.root));\n        _authorize(e, future);",
        "",
    )
    engine = replace(
        engine,
        "        accepted = e;\n        emit Advanced(e.blockRoot, e.height, e.stateRoot, e.nativeTimeMs);",
        "",
    )
    core = "contract R20Medium is Format {\n" + p(
        "function _authorize", "/// Any submitter"
    )
    base = base.rstrip()[:-1] + p("/// This verifier", "constructor(") + "}\n"
    core += p("constructor(", "PairPermit public immutable")
    checkcode = "        bytes32[" + str(len(MODULES)) + "] memory pins;\n"
    for i, k in enumerate(MODULES):
        checkcode += f"        pins[{i}] = {addr[k]}.codehash;\n"
    checkcode += (
        """
        if (address(this)!=HOST || keccak256(abi.encode(pins)) != 0x"""
        + pin
        + """
           || address(binding)!=address(permit) || address(helper)!=address(openings)
           || body!="""
        + addr["R20Body"]
        + """) revert BadBootstrap();
"""
    )
    core = replace(
        core,
        part(core, "        if (address(binding)", "        if (block.chainid"),
        checkcode,
    )
    core = replace(
        core,
        "R20Evidence evidence = new R20Evidence(body);",
        "R20Evidence evidence = verifier;",
    )
    core = replace(core, "        verifier = evidence;", "")
    core = replace(core, "        openings = helper;", "")
    core += p("function identities", "/// A validated")
    core += p("function latest", "function _slotMs")
    core += p("function effectiveRule", "// Evidence through")
    core += p("function advance", "function verify")
    core += (
        """
    function verify(Link[] calldata links) external onLink returns (FinalizedState memory) {
        (bool ok,bytes memory result) = """
        + addr["Checks"]
        + """.delegatecall(abi.encodeCall(Checks.verify,(links)));
        FinalizedState memory e = abi.decode(_result(ok,result),(FinalizedState));
        _remember(Observation(e, e.slot + 16, supportedSlot, e.rosterRoot));
        _authorize(e, links[0].selected.state.nextRosterRoot);
        accepted = e;
        emit Advanced(e.blockRoot, e.height, e.stateRoot, e.nativeTimeMs);
        return e;
    }
    function install(uint32 day,R20Roster.Entry[] calldata entries) external {
        _tables(abi.encodeCall(Tables.install,(day,entries)));
    }
    function reuse(bytes calldata plan, bytes calldata roster, bytes calldata rows) external {
        _tables(abi.encodeCall(Tables.reuse,(plan,roster,rows)));
    }
    function stage(bytes calldata payload) external returns (address page) {
        if(payload.length==0 || payload.length>6144 || payload.length%192!=0) revert BadRoster();
        bytes32 digest = keccak256(bytes.concat(hex"00",payload));
        if (staged[digest] != address(0)) revert AlreadyInstalled();
        page = address(new Inert(payload));
        if(page.codehash!=digest) revert BadRoster();
        staged[digest] = page;
    }
}
"""
    )
    return base + tables + sign + window + engine + core


def artpath(out, name):
    unit = {
        "TxGate": "R20Body",
        "SigGate": "R20Evidence",
        "Tables": "R20Medium",
        "Checks": "R20Medium",
        "Sign": "R20Medium",
        "Window": "R20Medium",
    }.get(name, name)
    return out / (unit + ".sol") / (name + ".json")


def generate(dest, profile, pin):
    reserve()
    load(BASE / "summary.json", PIN)
    files = json.loads((HERE / "pins.json").read_bytes())
    if profile == "turn-v26":
        files[C] = "473b7f5e3610b08c0aeb81362c44e4225f1e07a0c6e0d8043b15c7c6fa3cf167"
    else:
        check(profile == "fast", "wrong source")
    check(dest.resolve().parent == WORK and not dest.exists(), "fresh build")
    for path, digest in files.items():
        s = load(BASE / profile / path, digest).decode().replace("\r\n", "\n")
        if path == C:
            s = make(s, pin)
        if path == N + "R20Roster.sol":
            s = roster(s)
        if path == N + "R20Evidence.sol":
            s = evidence(s)
        if path == N + "R20Body.sol":
            s = body(s)
        if path == P:
            s = replace(s, "e.verifierVersion != 26", "e.verifierVersion != 27")
        target = dest / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(s, newline="\n")
    for cmd in [
        ["fmt", C, N + "R20Body.sol", N + "R20Evidence.sol", N + "R20Roster.sol"],
        ["build", "--offline", "--no-cache", "-j", "2", C],
    ]:
        subprocess.run(["forge", *cmd], cwd=dest, stdin=subprocess.DEVNULL, check=True)
    out = dest / "work/foundry-out"
    hashes = []
    rows = {}
    for name in (*MODULES, "R20Medium"):
        art = json.loads(artpath(out, name).read_bytes())
        init, code = [
            bytes.fromhex(art[k]["object"][2:])
            for k in ("bytecode", "deployedBytecode")
        ]
        check(not art["deployedBytecode"].get("immutableReferences"), "dynamic code")
        hashes.append(keccak(code))
        rows[name] = {
            "init": len(init),
            "runtime": len(code),
            "digest": hashes[-1].hex(),
            "creation": keccak(init).hex(),
        }
        print(name, len(init), len(code))
    computed = keccak(b"".join(hashes[:-1])).hex()
    print("modules", computed, flush=True)
    (dest / "sizes.json").write_text(json.dumps(rows, indent=2), newline="\n")
    check(computed == pin, "code pin")
    reserve()


if __name__ == "__main__":
    generate(
        WORK / sys.argv[1],
        sys.argv[2],
        "0de85c1aa2683a626cdf4783f18d415f84323f2766b33dc92d4cc18536a6285e",
    )
