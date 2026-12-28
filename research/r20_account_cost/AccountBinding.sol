// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IR20Roots} from "../r20_weights/IR20Roots.sol";
import {R20Weights} from "../r20_weights/R20Weights.sol";
import {IOldWindow} from "../r20_weights/R20LegacyWeights.sol";

interface IPairRoots is IR20Roots {
    function roots() external view returns (bytes32, bytes32);
    function schema() external view returns (uint16);
}

/// Pinned reweight_prefix SeatBook only. The window checks each key, key ID,
/// account and native order at installation. Initial pages have nonces 1..32.
library OldRows {
    error WrongRoster();

    function check(IOldWindow old) internal view returns (uint256 count) {
        bytes32 root;
        (root, count,,,) = old.roster(20746);
        if (root == 0 || old.authorized(20746) != root || count == 0 || count > 4096) revert WrongRoster();
    }

    function chunk(address book, uint256 start, uint256 count) internal view returns (address page, uint256 length) {
        page = address(uint160(uint256(keccak256(abi.encodePacked(hex"d694", book, uint8(1 + start / 128))))));
        length = count - start < 128 ? count - start : 128;
        if (page.code.length != 1 + length * 169) revert WrongRoster();
    }

    // Each node is two words [hash, subtotal]. Fold in place, carrying
    // unpaired nodes unchanged. Use one fixed scratch buffer for ABI hashing.
    function rebuild(address book, bytes memory data, uint256 count, uint64 w, uint64 x, uint64 f)
        internal
        view
        returns (bytes32)
    {
        if (data.length != count * 9) revert WrongRoster();
        bytes memory tree = new bytes(64 * count);
        bytes memory buf = new bytes(192);
        bytes32 leaf = keccak256("6529.ChainRosterLeaf.v1");
        bytes32 parent = keccak256("6529.MerkleSumNode.v1");
        uint256 sum;
        bytes32 top;
        for (uint256 base; base < count; base += 128) {
            (address page, uint256 n) = chunk(book, base, count);
            assembly ("memory-safe") {
                let scratch := add(buf, 32)
                mstore(scratch, leaf)
                let out := add(add(tree, 32), mul(64, base))
                let pos := add(add(data, 9), mul(base, 9))
                let end := add(out, mul(64, n))
                for { let row := 1 } lt(out, end) { row := add(row, 169) } {
                    extcodecopy(page, add(scratch, 32), row, 32)
                    extcodecopy(page, add(scratch, 64), add(row, 41), 32)
                    // Reads through the ninth byte of this record.
                    let packed := mload(pos)
                    let weight := and(shr(8, packed), 0xffffffffffffffff)
                    mstore(add(scratch, 96), weight)
                    mstore(add(scratch, 128), and(packed, 1))
                    mstore(add(scratch, 160), and(shr(1, packed), 1))
                    mstore(out, keccak256(scratch, 192))
                    mstore(add(out, 32), weight)
                    out := add(out, 64)
                    pos := add(pos, 9)
                }
            }
        }
        assembly ("memory-safe") {
            let scratch := add(buf, 32)
            let start := add(tree, 32)
            mstore(scratch, parent)
            for { let n := count } gt(n, 1) { n := shr(1, add(n, 1)) } {
                let out := start
                let end := add(start, mul(128, shr(1, n)))
                for { let p := start } lt(p, end) { p := add(p, 128) } {
                    mcopy(add(scratch, 32), p, 128)
                    mstore(out, keccak256(scratch, 160))
                    // All weights were checked at open, so each sum fits uint64.
                    mstore(add(out, 32), add(mload(add(scratch, 64)), mload(add(scratch, 128))))
                    out := add(out, 64)
                }
                if and(n, 1) { mcopy(out, end, 64) }
            }
            top := mload(start)
            sum := mload(add(start, 32))
        }
        if (sum != w) revert WrongRoster();
        return keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"), 20747, count, top, w, x, f));
    }
}

/// Local comparison. Consumers must pin the exact contracts and their constructor
/// arguments. They must require boundRoot before using the old account order.
contract AccountBinding {
    error Unavailable();
    error WrongRoot();
    error AlreadyBound();

    IOldWindow public immutable window;
    R20Weights public immutable weights;
    bool public immutable pairs;
    bytes32 public boundRoot;
    event Bound(bytes32 indexed root);

    constructor(IOldWindow old, bytes32 windowHash, R20Weights cache, bytes32 cacheHash, bool usePairs) {
        if (
            block.chainid != 31337 || address(old).codehash != windowHash || address(cache).codehash != cacheHash
                || old.bootstrap() != cache.bootstrap()
        ) revert Unavailable();
        if (usePairs && IPairRoots(address(cache.source())).schema() != 2) revert Unavailable();
        window = old;
        weights = cache;
        pairs = usePairs;
    }

    function bind() external {
        if (boundRoot != 0) revert AlreadyBound();
        bytes32 target = window.authorized(20747);
        (uint32 count, uint64 w, uint64 x, uint64 f) = weights.totals(20747);
        if (target == 0 || OldRows.check(window) != count) revert Unavailable();
        // In the pair lane only, the pinned opener already enforces the same
        // ordered key/account digest and count as the authenticated previous list.
        if (pairs) {
            (bytes32 prior, bytes32 next) = IPairRoots(address(weights.source())).roots();
            if (prior != window.authorized(20746) || next != target) revert WrongRoot();
        } else if (OldRows.rebuild(window.book(), weights.packed(20747), count, w, x, f) != target) {
            revert WrongRoot();
        }
        boundRoot = target;
        emit Bound(target);
    }
}
