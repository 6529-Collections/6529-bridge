// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// Narrow FIPS 205 verifier for pure SLH-DSA-SHA2-128s, empty context, 32-byte messages.
/// Experimental. The only cryptographic primitive here is SHA-256 (precompile 2).
library SLH {
    function verify(bytes32 pk, bytes32 message, bytes calldata signature) internal view returns (bool ok) {
        if (signature.length != 7856) return false;
        bytes16 r = bytes16(signature[:16]);
        // Hmsg expands to 30 bytes. Only the first MGF1 counter is needed.
        bytes32 inner = sha256(abi.encodePacked(r, pk, hex"0000", message));
        bytes32 digest = sha256(abi.encodePacked(r, bytes16(pk), inner, uint32(0)));

        assembly ("memory-safe") {
            // Scratch: seed || zeroes (64 bytes), compressed ADRS (22), hash input.
            // A second buffer collects the 14 FORS roots or 35 WOTS endpoints.
            let p := mload(0x40)
            let buf := add(p, 704)
            mstore(0x40, add(p, 1408))
            mstore(p, shl(128, shr(128, pk)))
            mstore(add(p, 32), 0)

            // The first 16 bytes of every hash are carried in the high half of a word.
            function thash(base, adrs, len) -> h {
                mstore(add(base, 54), adrs)
                if iszero(staticcall(gas(), 2, base, add(86, len), 0, 32)) { revert(0, 0) }
                if iszero(eq(returndatasize(), 32)) { revert(0, 0) }
                h := shl(128, shr(128, mload(0)))
            }
            function compress(base, adrs, from, len) -> h {
                mcopy(add(base, 86), from, len)
                h := thash(base, adrs, len)
            }
            // Ascend one binary tree, reading the authentication path in order.
            function ascend(base, prefix, path, index, depth, node) -> root {
                let ptr := add(base, 86)
                for { let j := 1 } iszero(gt(j, depth)) { j := add(j, 1) } {
                    switch and(index, 1)
                    case 0 {
                        mstore(ptr, node)
                        mstore(add(ptr, 16), calldataload(path))
                    }
                    default {
                        mstore(ptr, calldataload(path))
                        mstore(add(ptr, 16), node)
                    }
                    path := add(path, 16)
                    index := shr(1, index)
                    node := thash(base, or(prefix, or(shl(32, j), index)), 32)
                }
                root := node
            }
            // One XMSS leaf. Each 4-bit digit determines the omitted WOTS chain steps.
            function wots(base, target, prefix, pos, msgRoot) -> node {
                let checksum := 480
                for { let i := 0 } lt(i, 32) { i := add(i, 1) } {
                    checksum := sub(checksum, and(shr(sub(252, mul(i, 4)), msgRoot), 15))
                }
                let digits := or(msgRoot, shl(116, checksum))
                for { let i := 0 } lt(i, 35) { i := add(i, 1) } {
                    let h := calldataload(add(pos, mul(i, 16)))
                    let addr := or(prefix, shl(32, i))
                    let digit := and(shr(sub(252, mul(i, 4)), digits), 15)
                    for { let j := digit } lt(j, 15) { j := add(j, 1) } {
                        mstore(add(base, 86), h)
                        h := thash(base, or(addr, j), 16)
                    }
                    mstore(add(target, mul(i, 16)), h)
                }
                node := compress(base, or(prefix, shl(96, 1)), target, 560)
            }

            // 168 message bits, then 54 tree bits in 7 bytes and 9 leaf bits in 2.
            let tree := and(shr(32, digest), 0x3fffffffffffff)
            let leaf := and(shr(16, digest), 511)
            let pos := add(signature.offset, 16)
            let key := or(shl(104, tree), shl(64, leaf))
            let fors := or(key, shl(96, 3))
            for { let i := 0 } lt(i, 14) { i := add(i, 1) } {
                let index := or(shl(12, i), and(shr(sub(244, mul(i, 12)), digest), 4095))
                mstore(add(p, 86), calldataload(pos))
                let node := thash(p, or(fors, index), 16)
                let root := ascend(p, fors, add(pos, 16), index, 12, node)
                mstore(add(buf, mul(i, 16)), root)
                pos := add(pos, 208)
            }
            let msgRoot := compress(p, or(key, shl(96, 4)), buf, 224)
            for { let layer := 0 } lt(layer, 7) { layer := add(layer, 1) } {
                let prefix := or(shl(168, layer), shl(104, tree))
                let node := wots(p, buf, or(prefix, shl(64, leaf)), pos, msgRoot)
                msgRoot := ascend(p, or(prefix, shl(96, 2)), add(pos, 560), leaf, 9, node)
                pos := add(pos, 704)
                leaf := and(tree, 511)
                tree := shr(9, tree)
            }
            ok := and(
                eq(pos, add(signature.offset, signature.length)),
                eq(shr(128, msgRoot), and(pk, 0xffffffffffffffffffffffffffffffff))
            )
        }
    }
}
