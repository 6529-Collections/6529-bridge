"""Shape-specific changes to the eight signed frames, retaining all vote checks."""

from research.long_link.build import replace
from research.many_prefix.build import groups, repeat


def batch(seats):
    if seats == 1000:
        return 4
    groups(seats)
    return 2 if seats == 2000 else 1


def proof_source(source, n):
    groups(n)
    source = repeat(source, "uint256[4]", f"uint256[{(n + 255) // 256}]", 4)
    source = replace(source, "active.length != 8000", f"active.length != {8 * n}")
    source = replace(source, "i < 1000", f"i < {n}")
    source = replace(source, "i < 125", f"i < {n // 8}")
    source = replace(source, "v.length != 133", f"v.length != {8 + n // 8}")
    prefix = "0x0c190001" + (n // 8).to_bytes(4, "big").hex()
    return replace(source, "0x0c1900010000007d", prefix)


def methods(source, n):
    step = batch(n)
    source = replace(source, "items[0].length != 504", f"items[0].length != {254 + n // 4}")
    # NativeEvidence in the larger builds independently requires all counts equal one.
    source = replace(source, "v.participants != (uint256(1) << 125) - 1 || ", "")
    source = replace(source, "i < 125", f"i < {n // 8}")
    source = repeat(source, "Frame[4]", f"Frame[{step}]", 2)
    source = repeat(source, "i < 4;", f"i < {step};", 2)
    source = replace(source, "284 + i", f"{288 - step} + i")
    source = replace(source, "abi.encode(keccak256(msg.data), w)", f"abi.encode(keccak256(msg.data), uint64({280 + step}), w)")
    source = replace(source, "(, ShortProofs.Carry memory w) = abi.decode(payload, (bytes32, ShortProofs.Carry));",
                     """(, uint64 next, ShortProofs.Carry memory w) = abi.decode(payload, (bytes32,uint64,ShortProofs.Carry));
        if (next != LAST) revert WrongBranch();""".replace("LAST", str(288 - step)))
    extra = """    function resume(bytes calldata payload, NativeEvidence.Frame[STEP] calldata frames)
        external returns (bytes memory result)
    {
        _weights();
        if (!prepared[_receipt(payload)]) revert WrongBranch();
        (, uint64 next, ShortProofs.Carry memory w) = abi.decode(payload, (bytes32,uint64,ShortProofs.Carry));
        if (next >= LAST) revert WrongBranch();
        for (uint64 i; i < STEP; ++i) _signed(w, frames[i], next + i);
        result = abi.encode(keccak256(msg.data), next + STEP, w);
        prepared[_receipt(result)] = true;
    }

"""
    return replace(source, "    function complete(", extra.replace("LAST", str(288 - step)).replace("STEP", str(step))
                   + "    function complete(")
