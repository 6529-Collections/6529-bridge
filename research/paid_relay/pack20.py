"""Lossless predecessor dictionary for the synthetic 296 -> 304 paid update.

The dictionary is a STOP page made during preparation from actual reader
bytes and the packed claim. Only the accepted claim selects the page.
An independent check of the prior claim hash remains mandatory. The
native reader and all proof modules see the original uncompressed requests.
The 296 and 304 packet layouts are fixed for this comparison. Other inputs
can still use the legacy LZ entry point. No proof generation or live RPC.
"""
from contextlib import redirect_stdout
from dataclasses import replace
import json
import sys

from eth_abi import decode, encode
from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE, build, check, digest
from research.indexed.conformance import PREPARE, PREVIEW
from research.indexed.replay import install, local, selector
from research.indexed.state_machine import Step, raw, word
from . import wire19
from .combined import compile_gate, floor, gate_sources
from .cycle import compare, verify_storage
from .module_build import optimize
from .trial import ARGS, Trial, call


MAGIC = bytes.fromhex("52940520")
BASE = wire19.PINS["modules"]
RUNTIME = "3df46ebd8241dd47bb5c363251de31f3bfa2d14b925af4394b3447d671d85798"
PAGE_SHA = "327d513424c0c4c027abca8170d72b1a9c6e474ab4d4957b3b3583dbe0e106b0"

# Destination offsets count from the wire19 tag. Sources count from the
# original 296 reader ABI after the selector. All intervals are half open.
# Only copied literal locations are specified here. No witness bytes or
# roots are built into the decoder.
RANGES = (
    # Network and state fields of 296, 304 and 319.
    (8, 32, 32), (40, 320, 32), (72, 544, 32),
    (104, 800, 64), (168, 1120, 32), (200, 1184, 32),
    (232, 192, 64), (296, 512, 32), (328, 576, 32),
    (360, 15840, 64), (424, 16160, 32),
    # Transaction history paths for 297, 265, 288, 305.
    (488, 2976, 162), (655, 3143, 128), (783, 3303, 32), (815, 2439, 32),
    (847, 2080, 130), (977, 2242, 165),
    (1142, 2528, 130), (1272, 2690, 165),
    (1437, 3424, 130), (1572, 3591, 64), (1700, 3687, 32),
    # Parent finality siblings from the slot 319 frame. Absent bitmap
    # and the previous two assignment sheets in reverse epoch order.
    (2051, 4320, 32), (2083, 16619, 64),
    (3334, 6560, 512), (3846, 7488, 352), (4198, 7104, 352),
    # Last 296 frame = first 304 frame, including the three node hashes.
    (5098, 16864, 64), (5162, 17184, 32), (5194, 17278, 98),
    (5292, 17472, 96), (5388, 17600, 11), (5399, 17643, 64),
)
SIZE = 8639
# The predecessor report is exactly the packed inverse of Burst._expand.
# Pairs are byte positions and lengths in the expanded 56-word Claim.
PRIOR = (
    (0, 160), (224, 96), (640, 64), (896, 64), (1024, 64), (1312, 32), (1760, 32),
    (376, 8), (408, 8), (504, 8), (536, 8),
    (760, 8), (824, 8), (1144, 8), (1208, 8), (860, 4), (1244, 4),
)
REMOVED = sum(n for _, _, n in RANGES)


def pieces():
    """Yield (start, length, page offset) in order, None for literals."""
    pos, page = 4, 1
    for target, source, length in RANGES:
        check(pos <= target < target + length <= SIZE and 0 <= source <= 17728 - length,
              "dictionary range")
        if target != pos:
            yield pos, target - pos, None
        yield target, length, page
        pos = target + length
        page += length
    yield pos, SIZE - pos, None


def prior_report(initial):
    """For the default pinned deployment, read the independently verified 296 call."""
    test = json.loads((HERE / "cached.json").read_bytes())["tests"]["two"]
    previous = Step.load(test["steps"][0], test["latest"])
    check(initial == previous.first, "different checkpoint needs an explicit prior report")
    return decode(["bytes", "bytes"], previous.last[4:])[0]


def dictionary(first, report=None):
    """Independently expand the bounded legacy reader packet for 296."""
    if report is None:
        report = prior_report(first)
    args = decode(PREPARE, first[4:])
    check(encode(PREPARE, args) == first[4:] and len(args[1]) == 1, "initial ABI")
    wire = args[1][0]
    check(wire[:4].hex() == "52940500" and int.from_bytes(wire[4:7], "big") == 17732,
          "initial packet")
    body = bytearray()
    p = 7
    while p < len(wire):
        check(p + 7 <= len(wire), "initial header")
        n = int.from_bytes(wire[p:p+2], "big")
        k = int.from_bytes(wire[p+2:p+4], "big")
        off = int.from_bytes(wire[p+4:p+7], "big")
        p += 7
        check(p+n <= len(wire) and len(body)+n+k <= 17732, "initial bounds")
        check(k or (n and off == 0 and p+n == len(wire)), "initial terminal")
        body.extend(wire[p:p+n])
        check(off+k <= len(body), "initial copy")
        body.extend(body[off:off+k])
        p += n
    check(len(body) == 17732, "initial length")
    check(len(report) == 584, "prior length")
    return b"\0" + b"".join(body[4+s:4+s+n] for _, s, n in RANGES) + report


def restore(wire, page):
    check(len(page) == 1 + REMOVED + 584 and page[0] == 0, "dictionary page")
    check(len(wire) == SIZE - REMOVED and wire[:4] == MAGIC, "compressed length or tag")
    out = bytearray(wire19.MAGIC)
    p = 4
    for _, n, offset in pieces():
        if offset is None:
            out.extend(wire[p:p+n])
            p += n
        else:
            out.extend(page[offset:offset+n])
    check(len(out) == SIZE and p == len(wire), "dictionary length")
    return bytes(out)


def stage(initial, follow, report=None):
    """Encode the follow-up using its accepted predecessor's prepare call and report."""
    if report is None:
        report = prior_report(initial)
    args = list(decode(ARGS, wire19.stage(follow)[4:]))
    original = args[3]
    packed = MAGIC + b"".join(original[start:start+n] for start, n, page in pieces() if page is None)
    check(args[0] == report and restore(packed, dictionary(initial, report)) == original,
          "use legacy packet for different history")
    args[0] = b""
    args[3] = packed
    return follow[:4] + encode(ARGS, args)


def sources(spec, code):
    """Return the tuned modules and the corresponding compact gate sources."""
    code, units = optimize(spec, code, gate_sources("cached", spec))
    return code, with_dictionary(wire19.wire_sources(units))


def with_dictionary(units):
    """Adapt only the Burst input path after the standard module build."""
    path = "research/indexed/Burst.sol"
    src = units[path].decode()
    store = []
    offset = 1
    for _, start, n in RANGES:
        store.append(f"mcopy(add(data,{offset}),add(reader,{start}),{n})")
        offset += n
    recover = []
    for claim_pos, n in PRIOR:
        store.append(f"mcopy(add(data,{offset}),add(expanded,{claim_pos}),{n})")
        recover.append(f"mcopy(add(p,{claim_pos}),add(retainedReport,{offset-1-REMOVED}),{n})")
        offset += n
    # 10-byte init code copies and returns its own trailing STOP data,
    # outside any callable runtime. CREATE has no external interaction.
    init = "61" + offset.to_bytes(2, "big").hex() + "80600a5f395ff3"
    check(len(init) == 20 and offset == REMOVED + 1 + 584, "page size")
    keep = f"""
    mapping(bytes32=>address) public retained;
    function _retain(bytes32 id,bytes calldata packet,bytes memory claim) private {{
        bytes memory old=_unpack(packet,Context(0,0,0,0),new bytes(96));
        if(old.length!=17988) return;
        address page;
        assembly ("memory-safe") {{
            let reader:=add(old,36)
            let expanded:=add(claim,32)
            let p:=mload(0x40)
            mstore(p,shl(176,0x{init}))
            let data:=add(p,10)
            {chr(10).join(store)}
            page:=create(0,p,{10 + offset})
        }}
        if(page.code.length!={offset}) revert Mismatch();
        retained[id]=page;
    }}
    function _prior() private view returns(bytes memory former) {{
        address page=retained[accepted];
        if(page.code.length!={offset}) revert Mismatch();
        former=new bytes(1792);
        uint256 ver=VERSION;
        assembly ("memory-safe") {{
            let p:=add(former,32)
            let retainedReport:=mload(0x40)
            extcodecopy(page,retainedReport,{1 + REMOVED},584)
            {chr(10).join(recover)}
            mstore(add(p,960),ver)
            mstore(add(p,1280),mload(add(p,896)))
            for {{let k:=0}} lt(k,2) {{k:=add(k,1)}} {{
                let t:=add(add(p,608),mul(k,384))
                let height:=mload(add(t,128))
                mstore(t,NETWORK)
                mstore(add(t,96),shr(3,height))
                mstore(add(t,160),height)
                mstore(add(t,256),SCHEDULE)
            }}
        }}
    }}
    """
    load = [f"extcodecopy(page,archive,1,{REMOVED})"]
    cursor = 4
    for start, n, page in pieces():
        if page is None:
            load.append(f"calldatacopy(add(w,{start}),add(wire.offset,{cursor}),{n})")
            cursor += n
        else:
            load.append(f"mcopy(add(w,{start}),add(archive,{page-1}),{n})")
    check(cursor == SIZE - REMOVED, "decoder size")
    # Reuse wire19's exact ABI expansion, replacing only the source of
    # literal ranges. Reserve a rounded buffer outside its output region.
    decoder = wire19.decoder()
    check(decoder in src and decoder.count("let w:=wire.offset") == 1, "typed gate")
    head, tail = decoder.split("calldatacopy(dst,calldatasize(),19488)")
    head = head.replace(f"wire.length!={SIZE}", f"wire.length!={cursor}")
    head = head.replace("address helper=", f"""
        address page=retained[accepted];
        if(page.code.length!={offset}) revert Mismatch();
        address helper=""")
    head = head.replace("let w:=wire.offset", f"""
            let w:=add(mload(0x40),19520)
            let archive:=add(w,{(SIZE + 31) & ~31})
            {chr(10).join(load)}""")
    updated = head + "calldatacopy(dst,calldatasize(),19488)" + tail.replace("calldatacopy(", "mcopy(")
    prepare = "_prepare(inspect(input,packets,hints),frame,evidence);"
    check(src.count(prepare) == 1 and src.count("0x52940519") == 1, "gate layout")
    src = src.replace(prepare, """Claim memory x=inspect(input,packets,hints);
        _prepare(x,frame,evidence);
        _retain(keccak256(abi.encode(domain,accepted,x)),packets[0],abi.encode(x));""")
    src = src.replace("0x52940519", "0x" + MAGIC.hex()).replace(decoder, keep + updated)
    # Reconstruct the previous Claim for this packet type only. The existing
    # keccak(domain,previous,former)==accepted check remains unconditional.
    for before, after in (
        ("(prior.length!=584 && prior.length!=616)", """(prior.length!=584 && prior.length!=616 &&
            !(prior.length==0 && depth==1 && atSlot==296 && packet.length>=4 &&
              bytes4(packet[:4])==0x52940520))"""),
        ("bytes memory former=_expand(prior[:584]);",
         "bytes memory former=prior.length==0 ? _prior() : _expand(prior[:584]);"),
        ("(depth==1 && prior.length!=584)", "(depth==1 && prior.length!=584 && prior.length!=0)"),
    ):
        check(src.count(before) == 1, "follow layout")
        src = src.replace(before, after)
    return {**units, path: src.encode()}


def follow_up(step, first, last):
    """Permit fresh opening and proof bytes for precisely the same public claim."""
    left, right = decode(ARGS, first[4:]), decode(["bytes", "bytes"], last[4:])
    check(first[:4] == step.first[:4] and last[:4] == step.last[:4], "call selector")
    check(first[4:] == encode(ARGS, left) and last[4:] == encode(["bytes", "bytes"], right),
          "noncanonical call")
    check(left[:-2] == decode(ARGS, step.first[4:])[:-2]
          and right[0] == decode(["bytes", "bytes"], step.last[4:])[0], "changed native inputs")
    frame, evidence = left[-2:]
    check(len(frame) == 1284 and evidence and len(right[1]) > 30008, "width-35 calls")
    split = 2 + 32 * int.from_bytes(evidence[:2], "big")
    check(split + 2 <= len(evidence)
          and split + 2 + 32 * int.from_bytes(evidence[split:split+2], "big") == len(evidence),
          "opening lengths")
    check(frame[32:96] == right[1][:32] + right[1][14056:14088], "opening roots")
    return replace(step, first=first, last=last)


def preview(trial, gate, step):
    """The untouched gate must request precisely this frame before either preparation."""
    frame = decode(ARGS, step.first[4:])[-2]
    proof = decode(["bytes", "bytes"], step.last[4:])[1]
    public = keccak(trial.read(gate, "IV()") + step.claim[:32])
    data = call(PREVIEW, frame[:32],
                raw("2a0ed15ecffe67b185bcad5f81a56a6d61074cdd4fe253822167719c82ae3f8c"),
                raw("5febc29705915886c2410529d9c5c5ef0a83c77517f2e47d066e4d9bf21a18b4"),
                int.from_bytes(public[:16], "little"), int.from_bytes(public[16:], "little"), proof)
    try:
        trial.rpc("eth_call", {"to": gate, "data": "0x" + data.hex()}, "latest")
    except ValueError as error:
        reply = raw(error.args[0]["data"])
        check(reply[:4] == selector("OpeningRequired(uint256,bytes)"), "opening preview")
        tail, full = decode(["uint256", "bytes"], reply[4:])
    else:
        raise ValueError("expected a new opening")
    check(len(full) == 96 + 17*128 and 0 < tail < len(proof), "preview length")
    indices = [int.from_bytes(full[i:i+32], "big") for i in range(96, 640, 32)]
    check(indices == sorted(set(indices)) and indices[-1] < 2**32, "preview indices")
    expected = (full[:96] + b"".join(i.to_bytes(4, "big") for i in indices)
                + full[640:1728] + keccak(full[1728:]))
    check(frame == expected, "preview frame mismatch")
    check(len(proof) - tail == 36928, "opening offset")
    return len(proof) - tail


def replay(spec, code, *, fresh=None):
    """Optional fresh(trial, gate, step) returns a legacy (advance, confirm) byte pair."""
    test = spec["tests"]["two"]
    first, step = (Step.load(row, test["latest"]) for row in test["steps"])
    with local(timestamp=step.native_ms // 1000 + 7100) as rpc:
        trial = Trial(rpc)
        addresses, setup = install("cached", spec, code, trial.send)
        gate = addresses["Burst"]
        runtime = raw(rpc("eth_getCode", gate, "latest"))
        check(0 < len(runtime) <= 24576 and keccak(runtime).hex() == RUNTIME, "gate runtime")
        boot = trial.send(first.first, 0, gate)[1] + trial.send(first.last, 1, gate)[1]
        parent = trial.read(gate, "accepted()")
        check(trial.read(gate, "latest()") == first.state, "bootstrap")
        calls = (step.first, step.last) if fresh is None else fresh(trial, gate, step)
        step = follow_up(step, *calls)
        offset = preview(trial, gate, step)
        report = decode(["bytes", "bytes"], first.last[4:])[0]
        prepare = stage(first.first, step.first, report)
        paid = selector("confirmPaid(bytes,bytes)") + step.last[4:]
        page = trial.read(gate, "retained(bytes32)", parent)
        stored = raw(rpc("eth_getCode", "0x" + page[-20:].hex(), "latest"))
        check(stored == dictionary(first.first, report) and digest(stored) == PAGE_SHA, "prior page bytes")
        statement = keccak(trial.read(gate, "domain()") + parent + step.claim)

        def trace(packet):
            gas = trial.send(packet, 1, gate)[1]
            tx = trial.receipt["transactionHash"]
            calls = rpc("debug_traceTransaction", tx, {"tracer": "callTracer"})["calls"]
            check([c["to"] for c in calls] == [addresses["Trial"], addresses["P128WhirModule"]],
                  "reader and openings")
            check(trial.read(gate, "pending(bytes32)", statement) == word(1)
                  and trial.read(gate, "accepted()") == parent, "pending")
            return gas, [(raw(c["input"]), raw(c["output"])) for c in calls]

        snap = rpc("evm_snapshot")
        legacy, original = trace(step.first)
        check(rpc("evm_revert", snap), "restore after legacy route")
        snap = rpc("evm_snapshot")
        args = list(decode(ARGS, prepare[4:]))
        wire = args[3]
        for bad in (wire[:-1], wire + b"\0", wire19.MAGIC + wire[4:],
                    wire[:4] + bytes([wire[4] ^ 1]) + wire[5:],
                    wire[:8] + bytes([wire[8] ^ 1]) + wire[9:],
                    wire[:-1] + bytes([wire[-1] ^ 1])):
            args[3] = bad
            trial.send(prepare[:4] + encode(ARGS, args), 1, gate, reject=selector("Mismatch()"))
            check(trial.read(gate, "pending(bytes32)", statement) == word(0)
                  and trial.read(gate, "accepted()") == parent, "invalid packet changed state")
        check(rpc("evm_revert", snap), "restore after controls")
        args[3] = wire
        args[0] = report[:-1] + bytes([report[-1] ^ 1])
        trial.send(prepare[:4] + encode(ARGS, args), 1, gate, reject=selector("Mismatch()"))
        check(trial.read(gate, "accepted()") == parent, "changed prior")
        prep, typed = trace(prepare)
        check(typed == original, "reader or proof request changed")
        check(typed[0][0][:-256] == wire19.expand(decode(ARGS, step.first[4:])[3]), "reader data")
        trial.send(step.first, 0, gate, reject=selector("Duplicate()"))
        snap = rpc("evm_snapshot")
        rpc("evm_setNextBlockTimestamp", step.native_ms // 1000 + 7200)
        direct = prep + trial.send(step.last, 2, gate)[1]
        check(trial.read(gate, "latest()") == step.state and trial.read(gate, "accepted()") == statement,
              "direct publication")
        verify_storage(rpc, gate, keccak(runtime), statement, b"")
        trial.send(paid, 1, gate, reject=selector("Duplicate()"))
        check(rpc("evm_revert", snap), "restore pending")
        result = compare(trial, gate, step, parent, statement, integrated=True)
        total = prep + result["scenarios"]["scheduled"]["confirmedGas"]
        check(total == prep + result["scenarios"]["accelerated"]["confirmedGas"], "different paths")
        lower = floor(prepare) + floor(paid)
        check(lower <= total and floor(prepare) <= prep and floor(paid) <= total-prep, "Prague floor")
        check(statement.hex() == "cad6d48f29267702e492e409505ab47cd1e16aa3604f0837386ad5e8e4f19a28"
              and (fresh is not None or keccak(paid[4:]).hex() ==
                   "80f47c2de62997f28413afe38923e86ecbd52bdf149290412e6b9835fcefa8bb"),
              "statement or delivery changed")
        return dict(gateGas=setup, initialGas=boot, prepGas=prep, directGas=direct, paidUpdateGas=total,
                    legacyPrepGas=legacy, minimumNonzeroBytesToRemove=max(0, (lower-5_000_000)//40+1),
                    floorGas=lower, prepareFloor=floor(prepare), confirmationFloor=floor(paid),
                    runtimeBytes=len(runtime), runtimeHash=keccak(runtime).hex(), pageBytes=len(stored),
                    pageSha256=digest(stored), prepareBytes=len(prepare), confirmationBytes=len(paid),
                    proofBytes=len(decode(["bytes", "bytes"], paid[4:])[1]), openingBytes=len(args[-1])-4,
                    prepareSha256=digest(prepare), readerSha256=digest(typed[0][0]), pathsSha256=digest(typed[1][0]),
                    previewOffset=offset, outputHash=keccak(paid[4:]).hex(),
                    removedBytes=len(wire19.stage(step.first))-len(prepare), rejected=trial.rejected, **result)


def experiment(*, fresh=None):
    """Measure the sealed case or build a fresh pair inside the same loopback session.

    Pass fresh(trial, gate, step) returning two uncompressed calls, for
    example from range_replay.pack_calls with this width-35 program. Only
    the two opening arguments and proof can vary. A fresh proof need not
    reproduce the sealed proof bytes or gas. Both paths check the preview.
    """
    spec, code = build("cached")
    code, units = optimize(spec, code, gate_sources("cached", spec))
    plain = wire19.wire_sources(units)
    units = with_dictionary(plain)
    code["Burst"] = compile_gate("cached", spec, tuned=False, sources=units)
    row = replay(spec, code, fresh=fresh)
    if fresh is None:
        code["Burst"] = compile_gate("cached", spec, tuned=False, sources=plain)
        base = wire19.replay(spec, code)
        for key in ("readerSha256", "pathsSha256", "statement", "outputHash", "scenarios"):
            check(row[key] == base[key], "baseline changed " + key)
        row.update(savedVsTuned=BASE[2]-row["paidUpdateGas"], sameCompilerBaseline=base,
                   savedGas=base["paidUpdateGas"]-row["paidUpdateGas"],
                   initialPremium=row["gateGas"]+row["initialGas"]-base["gateGas"]-base["initialGas"])
        row["totalPremium"] = row["initialPremium"] - row["savedGas"]
        check((base["paidUpdateGas"], row["paidUpdateGas"], row["gateGas"], row["initialGas"]) ==
              (5_345_064, 5_295_348, 60_077_207, 7_181_529), "meter drift")
    return row


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        report = experiment()
    print(json.dumps(report, indent=2, sort_keys=True))
