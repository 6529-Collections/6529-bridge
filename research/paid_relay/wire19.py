"""Local Prague comparison of two encodings of the same native E304 packet.

This optional frame layout covers the gapless 296 to 304 trial with the
original roster and the one omitted duty. The encoder requires a byte-for-byte
roundtrip. Use the existing LZ route for any other shape. This experiment
changes no proof bytes or validator duties. Deployment pins are specific to
these synthetic inputs and to the original compiler versions.
"""
from contextlib import redirect_stdout
import json
import sys

from eth_abi import decode, encode
from eth_hash.auto import keccak

from research.indexed.compile_lab import build, check, digest
from research.indexed.replay import install, local, selector
from research.indexed.state_machine import Step, raw, word
from .combined import MODULE_TUNE, TUNED, compile_gate, floor, gate_sources
from .cycle import compare, verify_storage
from .trial import ARGS, Trial

MAGIC = bytes.fromhex("52940519")


def expand(wire):
    check(wire[:4].hex() == '52940500', "wrong LZ wire")
    out = bytearray()
    p = 7
    while p < len(wire):
        check(p+7 <= len(wire), "LZ header")
        n = int.from_bytes(wire[p:p+2], 'big')
        k = int.from_bytes(wire[p+2:p+4], 'big')
        src = int.from_bytes(wire[p+4:p+7], 'big')
        check(p+7+n <= len(wire) and len(out)+n+k <= 19204, "LZ bounds")
        check(k or (n and src == 0 and p+7+n == len(wire)), "LZ terminal")
        out += wire[p+7:p+7+n]
        check(src+k <= len(out), "LZ source")
        out += out[src:src+k]
        p += 7+n
    check(p == len(wire) and len(out) == int.from_bytes(wire[4:7], "big") == 19204, "packet length")
    return bytes(out)


def schema():
    """Field positions relative to the canonical ABI after its 4-byte selector."""
    ops = []

    def put(p, v):
        ops.append(('set', p, v))

    def copy(p, src, n):
        ops.append(('copy', p, src, n))

    def lit(p, n):
        ops.append(('literal', p, n))

    lit(-4, 4)
    put(0, 640)
    put(608, 9408)
    # Shared fields from the first state. All roots and new hashes are literals.
    lit(32, 32)
    lit(32+288, 32)
    lit(32+512, 32)
    for p, slot in [(32, 296), (640, 304), (1216, 319)]:
        if p != 32:
            copy(p, 32, 544)
        else:
            put(p+32, 2)
            ops.append(('roster', p+352))
        put(p+64, slot)
        put(p+96, 20746*86400000+slot*300000)
        put(p+128, slot//8)
        lit(p+160, 64)
        lit(p+480, 32)
        lit(p+544, 32)
    put(1824, 1280)
    put(1856, 3552)
    put(1888, 8512)
    for i, (p, size) in enumerate([(2048, 359), (2464, 782), (3296, 391), (3744, 391)]):
        put(1920+32*i, p-1920)
        put(p, size)
    # Five paths share the transaction section, common peaks and upper siblings.
    for p, slot in [(2080, 297), (2496, 265), (2887, 288), (3328, 305), (3776, 313)]:
        lit(p, 130)
        if p == 2080:
            lit(p+130, 32)
        else:
            copy(p+130, 2080+130, 32)
        lit(p+162, 5)
        head = p+167
        if slot == 297:
            lit(head, 192)
        elif slot<297:
            lit(head, 160)
            copy(head+160, 2247+96, 32)
            copy(head+192, 2247+160, 32)
        elif slot == 305:
            lit(head, 160)
            copy(head+160, 2247+128, 64)
        else:
            lit(head, 128)
            copy(head+128, 3495+128, 96)
    copy(1792, 3776+34, 32)

    put(4192, 11)
    sizes = [256, 659, 723, 239, 175, 207, 175, 512, 352, 352, 452]
    heads = [4576, 4864, 5568, 6336, 6624, 6848, 7104, 7328, 7872, 8256, 8640]
    for i, (p, n) in enumerate(zip(heads, sizes, strict=True)):
        put(4224+32*i, p-4224)
        put(p, n)
    # Finality, previous and current participation and four mixes.
    lit(4608, 13)
    copy(4621, 2080+34, 32)
    lit(4653, 8)
    copy(4661, 3328+34, 32)
    copy(4693, 4613, 40)
    lit(4733, 131)
    lit(4896, 9)
    # A run of 511 FF bytes. The first byte of the next path overwrites byte 512.
    put(4905, -1)
    for n in (32, 64, 128, 256):
        copy(4905+n, 4905, n)
    lit(5416, 139)
    lit(5600, 691)
    copy(6291, 5523, 32)
    mixes = [(6368, 239, 160, 6163), (6656, 175, 64, 5491), (6880, 207, 128, 6195), (7136, 175, 96, 6735)]
    for p, size, share, off in mixes:
        lit(p, size-share)
        copy(p+size-share, off, share)
    lit(7360, 512)
    lit(7904, 352)
    lit(8288, 352)
    lit(8672, 452)
    # Seven frontier peaks. The first four are already in the history paths.
    put(9152, 7)
    copy(9184, 2247+160, 32)
    copy(9216, 2247+128, 32)
    copy(9248, 3495+128, 32)
    copy(9280, 3943+96, 32)
    lit(9312, 96)
    # The first of nine frames has one fewer branch sibling.
    put(9408, 9)
    for j in range(9):
        p = 9728+j*1056-32*min(1, j)
        put(9440+j*32, p-9440)
        ops.append(('frame', p, j))
    return ops


def packed(packet, roster):
    src = expand(packet)
    out = bytearray(19204)
    wire = bytearray(MAGIC)

    def take(pos, n):
        out[pos:pos+n] = src[pos:pos+n]
        wire.extend(src[pos:pos+n])

    for op, p, *args in schema():
        p += 4
        if op == 'literal':
            take(p, *args)
        elif op == 'copy':
            start, n = args
            out[p:p+n] = out[start+4:start+4+n]
        elif op == 'set':
            out[p:p+32] = word(args[0] % (1 << 256))
        elif op == 'roster':
            out[p:p+32] = roster
        elif op == 'frame':
            j = args[0]
            slot = 320+j
            out[p:p+544] = out[36:580]
            out[p+64:p+160] = word(slot)+word(20746*86400000+slot*300000)+word(slot//8)
            take(p+160, 64)
            take(p+480, 32)
            take(p+574, 98)
            out[p+672:p+768] = word(736)+word(864)+word(3)
            take(p+768, 96)
            out[p+864:p+896] = word(139 if j else 107)
            off = p+896
            take(off, 43 if j else 11)
            off += 43 if j else 11
            out[off:off+32] = out[4772:4804]
            take(off+32, 64)
        else:
            raise ValueError(op)
    check(src == out, "shape requires legacy packet")
    return bytes(wire)


def decoder():
    body = []
    cursor = len(MAGIC)
    for op, p, *args in schema():
        addr = f"add(d,{p})" if p >= 0 else "dst"
        if op == 'literal':
            n = args[0]
            body.append(f"calldatacopy({addr},add(w,{cursor}),{n})")
            cursor += n
        elif op == 'copy':
            start, n = args
            body.append(f"mcopy({addr},add(d,{start}),{n})")
        elif op == 'set':
            v = 'not(0)' if args[0] == -1 else args[0]
            body.append(f"mstore({addr},{v})")
        elif op == 'roster':
            body.append(f"mstore({addr},mload(ctx))")
        else:
            check(op == 'frame', "schema operation")
    text = "\n".join(body)
    # Zero the rounded memory region. Recreate the 19204-byte request and
    # append the unchanged 256-byte reader trailer. Every sibling first
    # appears in calldata. The decoder carries no prepared proof hashes.
    return f"""
    function _typed(bytes calldata wire,Context memory ctx,bytes memory prefix) private view returns(bytes memory out) {{
        if(depth!=1 || atSlot!=296 || wire.length!={cursor+365+8*397} || prefix.length!=96) revert Mismatch();
        address helper=address(source);
        assembly ("memory-safe") {{
            let w:=wire.offset
            out:=mload(0x40)
            mstore(out,19460)
            let dst:=add(out,32)
            let d:=add(dst,4)
            mstore(0x40,add(dst,19488))
            calldatacopy(dst,calldatasize(),19488)
            {text}
            let t:=add(d,9728)
            let a:=add(w,{cursor})
            for {{let slot:=320}} lt(slot,329) {{slot:=add(slot,1)}} {{
                mcopy(t,add(d,32),544)
                mstore(add(t,64),slot)
                mstore(add(t,96),add(1792454400000,mul(slot,300000)))
                mstore(add(t,128),shr(3,slot))
                calldatacopy(add(t,160),a,64)
                calldatacopy(add(t,480),add(a,64),32)
                calldatacopy(add(t,574),add(a,96),98)
                mstore(add(t,672),736)
                mstore(add(t,704),864)
                mstore(add(t,736),3)
                calldatacopy(add(t,768),add(a,194),96)
                let n:=add(11,shl(5,gt(slot,320)))
                mstore(add(t,864),add(96,n))
                calldatacopy(add(t,896),add(a,290),n)
                mstore(add(add(t,896),n),mload(add(d,4768)))
                calldatacopy(add(add(t,928),n),add(add(a,290),n),64)
                t:=add(t,add(1013,n))
                a:=add(a,add(354,n))
            }}
            mstore(t,helper)
            mcopy(add(t,32),ctx,128)
            mcopy(add(t,160),add(prefix,32),96)
        }}
    }}
    """


def stage(first):
    vals = list(decode(ARGS, first[4:]))
    check(encode(ARGS, vals) == first[4:], "non-canonical fixture")
    vals[3] = packed(vals[3], vals[1][0])
    return first[:4]+encode(ARGS, vals)


def wire_sources(sources):
    path = "research/indexed/Burst.sol"
    src = sources[path]
    fn = b"function _unpack("
    start = b"address helper=address(source);\n        if(prefix"
    dispatch = b"if(wire.length>=4 && bytes4(wire[:4])==0x52940519) return _typed(wire,ctx,prefix);\n        "
    check(src.count(fn) == 1 and src.count(start) == 1, "native unpacker")
    src = src.replace(start, dispatch + start)
    return {**sources, path: src.replace(fn, decoder().encode() + fn)}


def compile_wire(spec, code, modules=False):
    sources = gate_sources("cached", spec)
    if modules:
        from .module_build import optimize
        code, sources = optimize(spec, code, sources)
    code['Burst'] = compile_gate("cached", spec, tuned=True, sources=wire_sources(sources))
    return code


def replay(spec, code):
    test = spec["tests"]["two"]
    first, step = (Step.load(row, test["latest"]) for row in test["steps"])
    prepare = stage(step.first)
    paid = selector("confirmPaid(bytes,bytes)") + step.last[4:]

    with local(timestamp=step.native_ms // 1000 + 7100) as rpc:
        trial = Trial(rpc)
        addresses, setup = install("cached", spec, code, trial.send)
        gate = addresses["Burst"]
        runtime = raw(rpc("eth_getCode", gate, "latest"))
        check(0 < len(runtime) <= 24576, "gate code size")
        boot = trial.send(first.first, 0, gate)[1] + trial.send(first.last, 1, gate)[1]
        check(trial.read(gate, "latest()") == first.state, "bootstrap")
        parent = trial.read(gate, "accepted()")
        statement = keccak(trial.read(gate, "domain()") + parent + step.claim)

        def trace(packet):
            gas = trial.send(packet, 1, gate)[1]
            tx = trial.receipt["transactionHash"]
            tree = rpc("debug_traceTransaction", tx, {"tracer": "callTracer"})
            children = tree["calls"]
            check([c["to"] for c in children] == [addresses["Trial"], addresses["P128WhirModule"]],
                  "native and verifier targets")
            check(trial.read(gate, "accepted()") == parent and
                  trial.read(gate, "pending(bytes32)", statement) == word(1), "preparation state")
            return gas, [(raw(c["input"]), raw(c["output"])) for c in children]

        snap = rpc("evm_snapshot")
        fallback, original = trace(step.first)
        check(rpc("evm_revert", snap), "reset native reader")
        snap = rpc("evm_snapshot")
        args = list(decode(ARGS, prepare[4:]))
        wire = args[3]
        for changed in (wire[:-1], wire + b"\0", bytes([wire[0] ^ 1]) + wire[1:],
                        wire[:4] + bytes([wire[4] ^ 1]) + wire[5:],
                        wire[:8] + bytes([wire[8] ^ 1]) + wire[9:],
                        wire[:-1] + bytes([wire[-1] ^ 1])):
            args[3] = changed
            trial.send(prepare[:4] + encode(ARGS, args), 1, gate, reject=selector("Mismatch()"))
            check(trial.read(gate, "pending(bytes32)", statement) == word(0)
                  and trial.read(gate, "accepted()") == parent, "invalid packet changed state")
        check(rpc("evm_revert", snap), "reset controls")
        prep, typed = trace(prepare)
        check(typed == original, "reader or proof module request changed")
        check(typed[0][0][:-256] == expand(decode(ARGS, step.first[4:])[3]), "original reader packet")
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
        check(floor(prepare) <= prep and floor(paid) <= total - prep, "below Prague floor")
        return dict(gateGas=setup, initialGas=boot, runtimeHash=keccak(runtime).hex(), runtimeBytes=len(runtime),
                    prepGas=prep, originalTransportGas=fallback, directGas=direct, paidUpdateGas=total,
                    floorGas=floor(prepare)+floor(paid), confirmationFloor=floor(paid), rejected=trial.rejected,
                    preparationBytes=len(prepare), removedBytes=len(step.first)-len(prepare), confirmationBytes=len(paid),
                    prepareSha256=digest(prepare), outputHash=keccak(paid[4:]).hex(),
                    readerSha256=digest(typed[0][0]), pathsSha256=digest(typed[1][0]), **result)


PINS = {
    "tuned": (59_434_141, 6_630_467, 5_446_211,
              "bea0e5100f4c2587d0a41fc71d9b4727e0b6d93cd3f9bbb3abd2a03da74798f5"),
    "modules": (60_502_644, 6_460_522, 5_342_558,
                "09ab9d07e80f5af443bfd80c13e9c7fca1da5e094ae9ec9936c7ee823b4e7d7c"),
}


def experiment():
    spec, original = build("cached")
    results = {}
    for profile, baseline in (("tuned", TUNED), ("modules", MODULE_TUNE)):
        code = compile_wire(spec, original.copy(), modules=profile == "modules")
        row = replay(spec, code)
        check((row["gateGas"], row["initialGas"], row["paidUpdateGas"], row["runtimeHash"])
              == PINS[profile], "meter drift")
        check(row["prepareSha256"] == "8f1ce9507b59315b83598a2934ec768c922c63f059a9b2eb0446d98b83b98262"
              and row["statement"] == "cad6d48f29267702e492e409505ab47cd1e16aa3604f0837386ad5e8e4f19a28"
              and row["outputHash"] == "80f47c2de62997f28413afe38923e86ecbd52bdf149290412e6b9835fcefa8bb",
              "wire or publication changed")
        if profile == "modules":
            check(row["paidUpdateGas"] == row["directGas"] == row["prepGas"] + row["confirmationFloor"],
                  "confirmation floor")
        else:
            check(row["paidUpdateGas"] > row["directGas"], "delivery accounting")
        row["savedGas"] = baseline[3] - row["paidUpdateGas"]
        row["initialPremium"] = row["gateGas"] + row["initialGas"] - sum(baseline[:2])
        results[profile] = row
    return results


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        report = experiment()
    print(json.dumps(report, indent=2, sort_keys=True))
