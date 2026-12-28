// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IR20Roots} from "./IR20Roots.sol";

/// Inert code page, one leading STOP followed by native weight rows.
contract R20Page {
    constructor(bytes memory payload) {
        assembly ("memory-safe") {
            return(add(payload, 32), mload(payload))
        }
    }
}

/// Local consumer of independently authenticated, immutable 0c29 records.
/// The source and this deployment must be pinned by applications separately.
contract R20Weights {
    error Unauthenticated();
    error DifferentKeys();
    error BadWeightTable();
    error AlreadyOpen();
    error Unavailable();

    uint256 private constant PAGE = 2048;
    IR20Roots public immutable source;
    bytes32 public immutable bootstrap;
    bytes32 public immutable sourceCode;

    struct List {
        uint32 count;
        uint64 w;
        uint64 x;
        uint64 f;
        address[2] pages;
    }

    mapping(uint32 day => List) private opened;

    event TableOpened(uint32 indexed day, bytes32 indexed keysHash, bytes32 indexed weightsHash, uint32 count);

    constructor(IR20Roots verified, bytes32 expectedBootstrap, bytes32 expectedCodeHash) {
        source = verified;
        bootstrap = expectedBootstrap;
        sourceCode = expectedCodeHash;
        _check();
    }

    function _check() private view {
        if (
            block.chainid != 31337 || bootstrap == 0 || address(source).code.length == 0
                || address(source).codehash != sourceCode || source.bootstrap() != bootstrap
        ) revert Unauthenticated();
    }

    function _prior(uint32 day) internal view virtual returns (bytes32 keys, uint32 count) {
        (keys,, count,,,) = source.table(day);
    }

    function _write(bytes calldata rows) private returns (address page) {
        bytes memory payload = bytes.concat(hex"00", rows);
        page = address(new R20Page(payload));
        if (page.code.length != payload.length || page.codehash != keccak256(payload)) revert Unavailable();
    }

    function open(uint32 day, bytes calldata rows) external {
        _check();
        List storage d = opened[day];
        if (d.count != 0) revert AlreadyOpen();
        if (day == 0) revert BadWeightTable();
        (bytes32 keys, bytes32 weights, uint32 count, uint64 w, uint64 x, uint64 f) = source.table(day);
        if (
            keys == 0 || weights == 0 || count == 0 || count > 2 * PAGE || rows.length != 9 * count
                || keccak256(rows) != weights
        ) revert BadWeightTable();
        (bytes32 previous, uint32 n) = _prior(day - 1);
        if (previous != keys || n != count) revert DifferentKeys();
        uint256 total;
        uint256 active;
        uint256 first;
        for (uint256 offset; offset < rows.length; offset += 9) {
            uint64 weight = uint64(bytes8(rows[offset:]));
            uint8 flags = uint8(rows[offset + 8]);
            if (flags > 2) revert BadWeightTable();
            total += weight;
            if (flags == 1) first += weight;
            if (flags == 2) active += weight;
        }
        if (total == 0 || w != total || x != active || f != first) revert BadWeightTable();

        // No calls to the submitter. Both pages and totals commit together.
        uint256 end = rows.length < PAGE * 9 ? rows.length : PAGE * 9;
        d.pages[0] = _write(rows[:end]);
        if (end < rows.length) d.pages[1] = _write(rows[end:]);
        (d.count, d.w, d.x, d.f) = (count, w, x, f);
        emit TableOpened(day, keys, weights, count);
    }

    function totals(uint32 day) external view returns (uint32 count, uint64 w, uint64 x, uint64 f) {
        List storage d = opened[day];
        if (d.count == 0) revert Unavailable();
        return (d.count, d.w, d.x, d.f);
    }

    function row(uint32 day, uint32 index) external view returns (uint64 weight, bool first, bool active) {
        List storage d = opened[day];
        if (index >= d.count) revert Unavailable();
        address page = d.pages[index / PAGE];
        uint256 pos = 1 + 9 * (index % PAGE);
        assembly ("memory-safe") {
            extcodecopy(page, 0, pos, 9)
            weight := shr(192, mload(0))
            first := eq(byte(8, mload(0)), 1)
            active := eq(byte(8, mload(0)), 2)
        }
    }

    function packed(uint32 day) external view returns (bytes memory result) {
        List storage d = opened[day];
        if (d.count == 0) revert Unavailable();
        result = new bytes(9 * d.count);
        uint256 end = result.length < PAGE * 9 ? result.length : PAGE * 9;
        address page = d.pages[0];
        assembly ("memory-safe") {
            extcodecopy(page, add(result, 32), 1, end)
        }
        if (result.length > end) {
            page = d.pages[1];
            assembly ("memory-safe") {
                extcodecopy(page, add(add(result, 32), end), 1, sub(mload(result), end))
            }
        }
    }
}
