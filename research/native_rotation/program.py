"""Reconstruct the pinned guest text. The DSL is input to leanVM, never Python."""

import lzma
import re
from hashlib import sha256

# Values from the aggregation parameter dump for bindings-v0.26.0.
PARAMETERS = {
    "Y_TOWER": 1 << 64,
    "KECCAK_STATE": 13,
    "GRID0": 5,
    "W": 2,
    "V": 80,
    "DIGIT_GROUP": 4,
    "DIGIT_SUMS": [sum((i >> k) & 3 for k in (0, 2, 4, 6)) for i in range(256)],
    "CLAIM_HINT": 13,
    "LX_FRAME0": 7308236086524772352,
    "LX_FRAME": 3918753823693016515503078272609,
    "LX_LAST": 102,
    "WOTS_BLOCKS": 13,
    "LX_TARGET_SUM": 160,
    "LX_HEIGHT": 32,
    "LX_WINDOW": 8,
    "LX_LEAF_TYPE": 20282409603651670423947251286016,
    "LX_NODE_TYPE": 40564819207303340847894502572032,
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked(data, digest, name):
    require(sha256(data).hexdigest() == digest, f"different {name}")
    return data


def serialized():
    """Bind the checked leaf, R, chain starts and path to the raw signature digest."""
    slots = [("rnd", 0)] + [("starts", 2 * i) for i in range(80)]
    slots += [("sib", 2 * i) for i in range(32)]
    lines = []
    at = 0
    filled = 0
    current = []
    cells = []

    def emit(s):
        lines.append("    " + s)

    def push(expr, nbytes):
        nonlocal filled
        require(
            filled + nbytes <= 16 and (nbytes == 16 or filled % 8 + nbytes <= 8),
            "signature fragment crosses a limb",
        )
        current.append(f"{1 << (8 * filled)} * ({expr})")
        filled += nbytes
        if filled == 16:
            cells.append(" + ".join(current))
            current.clear()
            filled = 0

    emit("# Serialize the exact BE32 leaf, R, 80 chain values and 32 path nodes.")
    emit("wire = StackBuf(284)")
    emit('hint_witness(wire, "wire_parts")')
    # Check the native 16+4 split before packing each 20-byte value.
    for i in range(0, len(slots), 2):
        a, ia = slots[i]
        b, ib = slots[min(i + 1, len(slots) - 1)]
        emit(f"range_row({a}, {ia}, {b}, {ib}, 0)")
    push("tail + X32", 4)
    for j, (buf, slot) in enumerate(slots):
        offset = (4 + 20 * j) % 16
        require(offset == filled, "signature offset")
        if offset == 0:
            push(f"{buf}[{slot}]", 16)
        else:
            width = 8 if offset == 8 else 4
            parts = [f"wire[{at + i}]" for i in range(16 // width)]
            at += len(parts)
            if width == 8:
                emit(f"assert_in_k({parts[0]}, {parts[1]})")
            else:
                for i in (0, 2):
                    emit(f"lo{j}_{i} = [0, {parts[i]}]")
                    emit(f"hi{j}_{i} = [0, {parts[i + 1]}]")
                    emit(f"range_row(lo{j}_{i}, 0, hi{j}_{i}, 0, 0)")
            rebuilt = " + ".join(
                f"{1 << (8 * width * i)} * {value}" for i, value in enumerate(parts)
            )
            emit(f"assert {buf}[{slot}] == {rebuilt}")
            for part in parts:
                push(part, width)
        push(f"{buf}[{slot + 1}]", 4)
    require((at, len(cells), filled) == (284, 141, 8), "wrong wire length")
    cells.append(" + ".join(current))
    emit("raw_hash = StackBuf(2)")
    emit(f'keccak_cells([{", ".join(cells)}], raw_hash, len=2264)')
    emit("signer[GEN ** 6] = raw_hash[0]")
    emit("signer[GEN ** 7] = raw_hash[1]")
    return "\n".join(lines)


def guest(upstream, compressed):
    src = checked(
        upstream,
        "d2f8e2074cc826f74914b141bc900649c823b9c8d44e6e50c19fa218207ce451",
        "upstream guest",
    ).decode("utf8")
    main = checked(
        lzma.decompress(compressed, format=lzma.FORMAT_XZ, memlimit=32 << 20),
        "a5fa694c090126d5daeca21e75b2787ebdc81c4e4e7839737944171f06997b71",
        "application DSL",
    )
    params = ["# Constants from the unmodified upstream aggregation program."]
    for line in src.splitlines():
        if line.startswith(("BYTE_VALUES = ", "Y_TOWER = ", "KECCAK_STATE = ")):
            params.append(line)
    start = src.index("PAD_NODE = ")
    end = src.index("LX_NODE_TYPE = LX_NODE_TYPE_PLACEHOLDER")
    params.extend(src[start:end].splitlines())
    params.append("LX_NODE_TYPE = LX_NODE_TYPE_PLACEHOLDER")
    params = [p for p in params if not p.startswith(("SP_FRAME0 = ", "SP_FRAME = "))]
    constants = re.sub(
        r"\b[A-Z][A-Z_0-9]*_PLACEHOLDER\b",
        lambda match: str(PARAMETERS[match.group().removesuffix("_PLACEHOLDER")]),
        "\n".join(params),
    )
    start = src.index("@inline\ndef range_row(")
    end = src.index("# ======================== leanSPHINCS signature verification")
    body = src[start:end].rstrip()
    require(body.endswith("    return"), "unexpected signature subroutine")
    # Keep all upstream checks. Return the BE32 leaf without the padding bit.
    body = body.removesuffix("    return") + serialized() + "\n    return tail + X32"
    return checked(
        (constants + "\n\n" + body + "\n\n").encode() + main,
        "eb40b22d1d4b9deb248a1b913775a95c52ad27636a6163c0b5186b2a40d8ecbb",
        "reconstructed guest",
    )
