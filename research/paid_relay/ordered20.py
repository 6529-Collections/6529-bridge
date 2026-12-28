"""Compare the same paid proof with deeper fixed pages installed in order.

Private width-35 experiment. The fixed root and all dynamic proof checks
stay in the verifier. Only the lookup of complete, authenticated pages changes.
"""
from eth_abi import encode
from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE, MODULES, verified, check, compile_units, digest
from research.indexed.replay import selector
from research.indexed.state_machine import raw, word
from .combined import compile_gate
from .deep_cache import OLD_RUNTIME
from . import pack20
from .trial import call


# This verifier's only CREATE is a checked FixedDigests deployment. Page i
# must come from its (i+1)th CREATE. Check this at install time and never
# read beyond the installed prefix. Nonce 128 needs a two-byte RLP item.
ADDRESS = """function locate(pageIndex) -> page {
                let nonce := add(pageIndex,1)
                let wide := eq(nonce,128)
                mstore(0,or(shl(160,add(0xd694,shl(8,wide))),address()))
                mstore(32,or(shl(248,nonce),mul(wide,shl(240,0x180))))
                page := and(keccak256(10,add(23,wide)),0xffffffffffffffffffffffffffffffffffffffff)
            }"""


def ordered(source, depth, *, resume=False):
    check(depth in (12, 14, 16) or (resume and depth == 13), "page depth")
    src = source.decode()

    def change(before, after):
        nonlocal src
        check(src.count(before) == 1, "indexed verifier drift")
        src = src.replace(before, after)

    change("PAGE_BITS = 12;", f"PAGE_BITS = {depth};")
    change("mapping(uint256 => address) public fixedPage;", """
    uint256 public installed;

    function fixedPage(uint256 i) public view returns (address found) {
        if (i >= installed) return address(0);
        assembly ("memory-safe") {
            """ + ADDRESS + """
            found := locate(i)
        }
    }""")
    change("fixedPage[i]!=address(0)", "i!=installed")
    change("fixedPage[i]=store;", """installed=i+1;
        if (fixedPage(i)!=store) revert P128Field.InvalidProof();""")
    change("for { let ptr:=qb } lt(ptr,end) { ptr:=add(ptr,64) } {\n                    let index:=",
           ADDRESS + """
                let installedCount:=sload(installed.slot)
                for { let ptr:=qb } lt(ptr,end) { ptr:=add(ptr,64) } {
                    let index:=""")
    change("""mstore(0,shr(9,index))
                    mstore(32,fixedPage.slot)
                    let page:=sload(keccak256(0,64))""",
           """let pageNo:=shr(9,index)
                    if iszero(lt(pageNo,installedCount)) { status:=4 break }
                    let page:=locate(pageNo)""")
    return src.encode()


def build_gate(spec, original, depth, *, adapt=None):
    if adapt:
        code, sources = pack20.optimize(spec, original, pack20.gate_sources("cached", spec))
    else:
        code, sources = pack20.sources(spec, original)
    modules = {}
    name = MODULES[-1]
    path = "src/" + name + ".sol"
    for key, sha in spec["modules"].items():
        filename = key.split("/")[-1]
        data = sources["research/indexed/" + filename]
        modules[key] = data if digest(data) == sha else verified(HERE / "program" / filename, sha)
    modules[path] = ordered(modules[path], depth, resume=adapt is not None)
    meta = {}
    code.update(compile_units("0.8.30", modules, {name: path}, metadata=meta))
    runtime = bytes.fromhex(meta[name][0]["object"])
    check(not meta[name][0]["immutableReferences"] and 0 < len(runtime) <= 24576, "ordered runtime size")
    h = keccak(runtime)
    burst = "research/indexed/Burst.sol"
    check(sources[burst].count(OLD_RUNTIME.encode()) == 2, "WHIR runtime bindings")
    sources[burst] = sources[burst].replace(OLD_RUNTIME.encode(), h.hex().encode())
    if adapt:
        sources = adapt(sources, code)
    code["Burst"] = compile_gate("cached", spec, tuned=False, sources=sources)
    return code, h


def install(trial, code, nodes, depth, expected):
    addresses = {}
    setup = page_cost = 0
    for name in (*MODULES, "Initial", "RosterLite", "Trial", "Burst"):
        image = code[name]
        if name == "Burst":
            args = [addresses[n] for n in ("RosterLite", "Trial", MODULES[-1])]
            if "Resume" in code:
                addresses["Resume"], extra = trial.send(code["Resume"], 1)
                setup += extra
                args.append(addresses["Resume"])
            image += encode(["address"] * len(args), args)
        addresses[name], gas = trial.send(image, int(name == "Initial"))
        setup += gas
    whir = addresses[MODULES[-1]]
    check(keccak(raw(trial.rpc("eth_getCode", whir, "latest"))) == expected, "ordered code")
    check(trial.read(whir, "PAGE_BITS()") == word(depth), "ordered depth")
    count = 1 << (depth - 9)
    invalid = selector("InvalidProof()")

    def packet(index, corrupt=False):
        j = count + index
        pos = j * 16384
        hashes = nodes[pos:pos+16384]
        branch = []
        while j > 1:
            off = (j ^ 1) * 32
            branch.append(nodes[off:off+32])
            j >>= 1
        if corrupt:
            branch[-1] = word(0)
        return call("install(uint256,bytes,bytes32[])", index, hashes, branch)

    trial.send(packet(1), 0, whir, reject=invalid)
    trial.send(packet(0, True), 1, whir, reject=invalid)
    check(trial.read(whir, "installed()") == word(0), "premature installation")
    for i in range(count):
        check(trial.read(whir, "fixedPage(uint256)", i) == word(0), "uninstalled page")
        page_cost += trial.send(packet(i), i % 3, whir)[1]
        page = "0x" + trial.read(whir, "fixedPage(uint256)", i)[12:].hex()
        pos = (count + i) * 16384
        check(raw(trial.rpc("eth_getCode", page, "latest")) == b"\0" + nodes[pos:pos+16384], "page mismatch")
    trial.send(packet(0), 0, whir, reject=invalid)
    check(trial.read(whir, "installed()") == word(count), "incomplete table")
    return addresses, setup + page_cost, page_cost
