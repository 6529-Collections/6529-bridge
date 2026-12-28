"""Weighted successor pages. Preserve the public window and duty APIs."""

from research.long_link.build import replace
from research.long_slim.build import cut


def derive(source):
    source = replace(source, "/// A row is the native 122-byte public entry followed by 96 affine bytes.",
                     """/// Old rows carry native entries plus public affine preimages. Successor
    /// rows carry only uint64 weights. Both lists require full weighted openings.""")
    source = replace(source, "if (rows.length != n * 218) revert BadPage();",
                     """bool update = day == 20747;
        if (rows.length != n * (update ? 8 : 218)) revert BadPage();""")
    source = replace(source, "bytes memory payload = new bytes(1 + STRIDE * n);",
                     """bytes memory payload = new bytes(1 + (update ? 8 : STRIDE) * n);""")
    source = replace(source, "        for (uint256 i; i < n; ++i) {\n            uint256 p = i * 218;",
                     """        if (update) {
            address original = _complete(20746).pages[offset / PAGE];
            for (uint256 i; i < n; ++i) {
                bytes32 id;
                bytes32 account;
                uint8 eligible;
                assembly ("memory-safe") {
                    let row := add(1, mul(i, STRIDE))
                    extcodecopy(original, 0, row, 32)
                    id := mload(0)
                    extcodecopy(original, 0, add(row, 40), 33)
                    eligible := byte(0, mload(0))
                    account := mload(1)
                }
                uint64 weight = uint64(bytes8(rows[i * 8:]));
                if ((i + offset != 0 && prev >= id) || eligible != 1 || weight == 0) revert BadSeat();
                nodes[i] = keccak256(abi.encode(keccak256("6529.ChainRosterLeaf.v1"),
                    id, account, weight, false, true));
                sums[i] = weight;
                w += weight;
                prev = id;
            }
            x = w;
            assembly ("memory-safe") { calldatacopy(add(payload, 33), rows.offset, rows.length) }
        } else for (uint256 i; i < n; ++i) {
            uint256 p = i * 218;""")
    # The old and incoming lists in this bounded family are all active, none first.
    source = replace(source, "uint256(first) + eligible > 1", "first != 0 || eligible != 1 || weight == 0")
    source = replace(source, "mcopy(add(out, 41), add(key, 32), 128)",
                     """// Keep full account and both coordinates. Remove only the two
                // leading 16-byte zero runs from the validated G1 representation.
                mstore(add(out, 41), calldataload(add(add(rows.offset, p), 80)))
                mcopy(add(out, 73), add(key, 48), 48)
                mcopy(add(out, 121), add(key, 112), 48)""")

    # All public reads still require a fully opened list for the requested day.
    source = replace(source, "function _id(Day storage d, uint256 i)", "function _id(uint256 i)")
    source = replace(source, "address page = d.pages[i / PAGE];", "address page = lists[20746].pages[i / PAGE];")
    for name in ("position", "idsRange"):
        start = source.index("    function " + name + "(")
        end = source.index("    function ", start + 5)
        section = replace(source[start:end], "Day storage d = _complete(day);", "_complete(day);")
        source = source[:start] + replace(section, "_id(d, ", "_id(") + source[end:]
    source = replace(source, "uint256 pos = 33 + STRIDE * (i % PAGE);",
                     "uint256 pos = day == 20746 ? 33 + STRIDE * (i % PAGE) : 1 + 8 * (i % PAGE);")
    source = replace(source, """extcodecopy(page, 0, pos, 9)
            w := mul(byte(8, mload(0)), shr(192, mload(0)))""",
                     """extcodecopy(page, 0, pos, 8)
            w := shr(192, mload(0))""")
    source = replace(source, """                for { let i := 0 } lt(i, end) { i := add(i, 1) } {""",
                     """                if eq(day, 20747) {
                    extcodecopy(page, out, 1, mul(end, 8))
                    end := 0
                }
                for { let i := 0 } lt(i, end) { i := add(i, 1) } {""")
    source = replace(source, "            uint256 n = j == ", """            address original = lists[20746].pages[j];
            uint256 n = j == """)
    source = replace(source, "uint256 weight;\n                assembly", """uint256 weight;
                uint256 field = day == 20746 ? pos + 32 : 1 + 8 * i;
                assembly""")
    source = replace(source, "extcodecopy(page, 0, add(pos, 32), 8)", "extcodecopy(page, 0, field, 8)")
    source = replace(source, """extcodecopy(page, 0, pos, 32)
                        id := mload(0)
                        extcodecopy(page, add(key, 32), add(pos, 41), 128)""",
                     """extcodecopy(original, 0, pos, 32)
                        id := mload(0)
                        extcodecopy(original, add(key, 48), add(pos, 73), 48)
                        extcodecopy(original, add(key, 112), add(pos, 121), 48)""")
    return cut(source, "            uint256 pos = 33 + STRIDE * (j % PAGE);", "        }\n    }\n}",
               """            address original = lists[20746].pages[j / PAGE];
            uint256 pos = 1 + STRIDE * (j % PAGE);
            uint256 field = day == 20746 ? pos + 32 : 1 + 8 * (j % PAGE);
            assembly ("memory-safe") {
                extcodecopy(page, 0, field, 8)
                mstore(add(add(weights, 32), shl(5, i)), shr(192, mload(0)))
                let out := add(add(keys, 32), shl(7, i))
                extcodecopy(original, add(out, 16), add(pos, 73), 48)
                extcodecopy(original, add(out, 80), add(pos, 121), 48)
            }
""")
