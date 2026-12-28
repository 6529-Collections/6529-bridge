// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IR20Roots} from "../r20_weights/IR20Roots.sol";
import {R20Weights} from "../r20_weights/R20Weights.sol";
import {NativeFfg} from "../../test/r19/native/NativeFfg.sol";

/// Local arithmetic only. The caller supplies a hypothetical participation set.
/// Neither result authenticates a vote, an epoch, a block or a checkpoint.
contract VoteOnly {
    error DifferentProgram();
    error DifferentTable();
    error InvalidMask();

    IR20Roots private immutable source;
    bytes32 private immutable sourceCode;
    bytes32 private immutable bootstrap;
    R20Weights private immutable pages;
    bytes32 private immutable pagesCode;

    constructor(IR20Roots provider, bytes32 anchor, bytes32 codeHash, R20Weights cache, bytes32 cacheHash) {
        source = provider;
        sourceCode = codeHash;
        bootstrap = anchor;
        _check();
        pages = cache;
        pagesCode = cacheHash;
        if (address(cache) == address(0)) {
            if (cacheHash != 0) revert DifferentProgram();
        } else if (
            address(cache).code.length == 0 || address(cache).codehash != cacheHash
                || address(cache.source()) != address(provider) || cache.sourceCode() != codeHash
                || cache.bootstrap() != anchor
        ) {
            revert DifferentProgram();
        }
    }

    function _check() private view {
        if (
            block.chainid != 31337 || bootstrap == 0 || address(source).code.length == 0
                || address(source).codehash != sourceCode || source.bootstrap() != bootstrap
        ) revert DifferentProgram();
    }

    function direct(uint32 day, bytes calldata mask, bytes calldata rows) external view returns (uint64, bool) {
        _check();
        if (day == 0) revert DifferentTable();
        (bytes32 keys, bytes32 digest, uint32 n, uint64 w, uint64 x, uint64 f) = source.table(day);
        if (keys == 0 || digest == 0 || n == 0 || n > 4096 || rows.length != 9 * n) revert DifferentTable();
        bytes memory data = rows;
        if (keccak256(data) != digest) revert DifferentTable();
        (bytes32 prior,, uint32 count,,,) = source.table(day - 1);
        if (keys != prior || count != n) revert DifferentTable();
        return _score(mask, data, n, NativeFfg.Weights(w, x, f, true), true);
    }

    function cached(uint32 day, bytes calldata mask) external view returns (uint64, bool) {
        if (address(pages) == address(0) || address(pages).codehash != pagesCode) revert DifferentProgram();
        (uint32 n, uint64 w, uint64 x, uint64 f) = pages.totals(day);
        // The pinned cache validated all rows and both days' key digests once at open.
        return _score(mask, pages.packed(day), n, NativeFfg.Weights(w, x, f, true), false);
    }

    function _score(bytes calldata mask, bytes memory data, uint256 n, NativeFfg.Weights memory day, bool verify)
        private
        pure
        returns (uint64 credit, bool clears)
    {
        if (mask.length != (n + 7) / 8 || n % 8 != 0 && uint8(mask[mask.length - 1]) >> (n % 8) != 0) {
            revert InvalidMask();
        }
        if (data.length != 9 * n) revert DifferentTable();
        uint256 total;
        uint256 first;
        uint256 active;
        uint256 selected;
        // n <= 4096, so even a malformed total fits in 76 bits before comparison.
        unchecked {
            for (uint256 i; i < n; ++i) {
                uint256 word;
                // Load the word ending at this record's flag byte. Its low nine
                // bytes are weightBE64 || flags, including for the final record.
                assembly ("memory-safe") {
                    word := mload(add(add(data, 9), mul(i, 9)))
                }
                uint256 weight = uint64(word >> 8);
                uint8 flags = uint8(word);
                if (verify) {
                    if (flags > 2) revert DifferentTable();
                    total += weight;
                    if (flags == 1) first += weight;
                    if (flags == 2) active += weight;
                }
                if (flags == 2 && ((uint8(mask[i >> 3]) >> (i & 7)) & 1) != 0) selected += weight;
            }
        }
        if (verify && (total == 0 || day.w != total || day.x != active || day.f != first)) revert DifferentTable();
        if (selected > day.x) revert DifferentTable();
        credit = uint64(selected);
        clears = NativeFfg.justified(credit, day);
    }
}
