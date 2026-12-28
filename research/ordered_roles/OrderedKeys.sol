// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// Read already authenticated role pages. Each page starts with STOP and
/// contains up to 100 rows of ID, three 40-byte keys and the opening head.
library OrderedKeys {
    /// A witness lists 3 * seats big-endian uint16 ordinals. Ordinal
    /// 3 * seat + offset identifies vote, proposal and RANDAO in that order.
    /// Strictly increasing hashes prohibit repeating an ordinal or a key.
    /// With exactly that many in-range entries, every ordinal is visited.
    function valid(address[] memory pages, uint256 seats, bytes calldata order) internal view returns (bool) {
        uint256 keys = 3 * seats;
        if (seats == 0 || keys > 65536 || order.length != 2 * keys || pages.length != (seats + 99) / 100) {
            return false;
        }
        uint256 ok;
        assembly ("memory-safe") {
            ok := 1
            let previous := 0
            let end := add(order.offset, order.length)
            for { let ptr := order.offset } lt(ptr, end) { ptr := add(ptr, 2) } {
                let ordinal := shr(240, calldataload(ptr))
                if iszero(lt(ordinal, keys)) {
                    ok := 0
                    break
                }
                let seat := div(ordinal, 3)
                let page := mload(add(add(pages, 32), shl(5, div(seat, 100))))
                let pos := add(add(33, mul(mod(seat, 100), 184)), mul(mod(ordinal, 3), 40))
                extcodecopy(page, 0, pos, 40)
                let h := keccak256(0, 40)
                if and(iszero(eq(ptr, order.offset)), iszero(gt(h, previous))) {
                    ok := 0
                    break
                }
                previous := h
            }
        }
        return ok != 0;
    }
}
