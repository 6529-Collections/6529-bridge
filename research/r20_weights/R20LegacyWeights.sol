// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IR20Roots} from "./IR20Roots.sol";
import {R20Weights} from "./R20Weights.sol";

interface IOldWindow {
    function bootstrap() external view returns (bytes32);
    function roster(uint32 day) external view returns (bytes32, uint256, uint64, uint64, uint64);
    function authorized(uint32 day) external view returns (bytes32);
    function book() external view returns (address);
}

/// Adapter for the exact immutable SeatBook layout of the three reweight trials.
/// The window pins SeatBook creation, the code page order and all point checks.
contract R20LegacyWeights is R20Weights {
    IOldWindow public immutable window;
    bytes32 public immutable windowCode;
    bytes32 public legacyHash;
    uint32 public legacyCount;

    event KeyOrderBound(uint32 indexed day, bytes32 indexed keysHash, uint32 count);

    constructor(
        IR20Roots verified,
        bytes32 expectedBootstrap,
        bytes32 expectedCodeHash,
        IOldWindow legacy,
        bytes32 legacyCodeHash
    ) R20Weights(verified, expectedBootstrap, expectedCodeHash) {
        window = legacy;
        windowCode = legacyCodeHash;
        _bound();
    }

    function _bound() private view {
        if (
            address(window).code.length == 0 || address(window).codehash != windowCode
                || window.bootstrap() != bootstrap
        ) revert Unauthenticated();
    }

    function _prior(uint32 day) internal view override returns (bytes32 keys, uint32 count) {
        if (day != 20746) return super._prior(day);
        if (legacyCount == 0) revert Unavailable();
        return (legacyHash, legacyCount);
    }

    /// Read the original signed-list program's first pages in creation order.
    /// No key byte, page address, list count or root comes from the sender.
    function bindLegacy() external {
        if (block.chainid != 31337) revert Unauthenticated();
        _bound();
        if (legacyCount != 0) revert AlreadyOpen();
        (bytes32 old, uint256 count,,,) = window.roster(20746);
        if (old == 0 || window.authorized(20746) != old || (count != 1000 && count != 2000 && count != 4096)) {
            revert Unavailable();
        }
        address book = window.book();
        bytes memory keys = new bytes(count * 48);
        for (uint256 i; i < count; i += 128) {
            // SeatBook creates one page per append. Initial nonces are 1 through 32.
            address page = address(uint160(uint256(keccak256(abi.encodePacked(hex"d694", book, uint8(1 + i / 128))))));
            uint256 n = count - i < 128 ? count - i : 128;
            if (page.code.length != 1 + n * 169) revert Unavailable();
            _copy(page, n, keys, i);
        }
        legacyHash = keccak256(keys);
        legacyCount = uint32(count);
        emit KeyOrderBound(20746, legacyHash, legacyCount);
    }

    /// Reproduce the compressed encoding from previously checked points.
    /// The y-coordinate test matches CheckpointBls.checkEncoding.
    function _copy(address page, uint256 n, bytes memory keys, uint256 first) private view {
        bytes32 tag = keccak256("6529.KeyId.v1");
        for (uint256 j; j < n; ++j) {
            bytes32 id;
            bytes32 pointHash;
            assembly ("memory-safe") {
                let row := add(1, mul(j, 169))
                let dst := add(add(keys, 32), mul(add(first, j), 48))
                extcodecopy(page, 0, row, 32)
                id := mload(0)
                extcodecopy(page, dst, add(row, 73), 48)
                extcodecopy(page, 0, add(row, 121), 48)
                let hi := shr(128, mload(0))
                let mid := 0x0d0088f51cbff34d258dd3db21a5d66b
                let large :=
                    or(
                        gt(hi, mid),
                        and(
                            eq(hi, mid),
                            gt(mload(16), 0xb23ba5c279c2895fb39869507b587b120f55ffff58a9ffffdcff7fffffffd555)
                        )
                    )
                mstore8(dst, or(or(byte(0, mload(dst)), 128), shl(5, large)))
                pointHash := keccak256(dst, 48)
            }
            if (id != keccak256(abi.encode(tag, 4, pointHash))) revert DifferentKeys();
        }
    }
}
