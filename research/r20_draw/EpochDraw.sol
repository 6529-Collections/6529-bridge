// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {AccountBinding, OldRows} from "../r20_account_cost/AccountBinding.sol";
import {R20Weights, R20Page} from "../r20_weights/R20Weights.sol";

interface ISeed {
    function initialSeed(uint64 epoch) external view returns (bytes32);
    function network() external view returns (bytes32);
}

/// Native all-active trial rows. Bounds are fixed by the pinned immutable table.
library Weighted {
    error InvalidOrder();
    error NoSelection();

    function weight(bytes memory rows, uint256 i) internal pure returns (uint256 w) {
        assembly ("memory-safe") {
            // The word ends at the last byte of weightBE64.
            w := and(mload(add(add(rows, 8), mul(i, 9))), 0xffffffffffffffff)
        }
    }

    function index(bytes memory order, uint256 j) internal pure returns (uint256 value) {
        assembly ("memory-safe") {
            value := and(mload(add(add(order, 2), mul(2, j))), 65535)
        }
    }

    // A strict increase across n in-range indices proves uniqueness and
    // coverage. The old table is in strictly increasing native key ID order.
    function verify(bytes memory order, bytes32[] memory accounts) internal pure {
        uint256 n = accounts.length;
        if (n == 0 || order.length != 2 * n) revert InvalidOrder();
        bytes32 last;
        uint256 prev;
        for (uint256 j; j < n; ++j) {
            uint256 i = index(order, j);
            if (i >= n) revert InvalidOrder();
            bytes32 a = accounts[i];
            if (j != 0 && (a < last || (a == last && i <= prev))) revert InvalidOrder();
            last = a;
            prev = i;
        }
    }

    function linear(bytes memory rows, uint256 n, uint256 rank) internal pure returns (uint256) {
        for (uint256 i; i < n; ++i) {
            uint256 w = weight(rows, i);
            if (rank < w) return i;
            unchecked {
                rank -= w;
            }
        }
        revert NoSelection();
    }

    function cumulative(bytes memory rows, uint256 n) internal pure returns (uint256[] memory sums) {
        sums = new uint256[](n);
        uint256 total;
        for (uint256 i; i < n; ++i) {
            total += weight(rows, i);
            sums[i] = total;
        }
    }

    function upper(uint256[] memory sums, uint256 rank) internal pure returns (uint256 lo) {
        uint256 hi = sums.length;
        while (lo < hi) {
            uint256 mid = (lo + hi) / 2;
            if (rank < sums[mid]) hi = mid;
            else lo = mid + 1;
        }
        if (lo == sums.length) revert NoSelection();
    }

    /// Sort eight rank indices, then advance through the table once. Equal
    /// ranks can select the same key. Return results in original slot order.
    function merge(bytes memory rows, uint256 n, uint256[8] memory ranks)
        internal
        pure
        returns (uint256[8] memory positions)
    {
        uint256[8] memory order;
        for (uint256 j; j < 8; ++j) {
            uint256 k = j;
            while (k != 0 && ranks[order[k - 1]] > ranks[j]) {
                order[k] = order[k - 1];
                --k;
            }
            order[k] = j;
        }
        if (n == 0) revert NoSelection();
        uint256 i;
        uint256 end = weight(rows, 0);
        for (uint256 j; j < 8; ++j) {
            uint256 slot = order[j];
            uint256 rank = ranks[slot];
            while (rank >= end) {
                if (++i >= n) revert NoSelection();
                end += weight(rows, i);
            }
            positions[slot] = i;
        }
    }

    function roster(bytes memory order, bytes memory rows, uint256 rank) internal pure returns (uint256) {
        for (uint256 j; j < order.length / 2; ++j) {
            uint256 i = index(order, j);
            uint256 w = weight(rows, i);
            if (rank < w) return i;
            unchecked {
                rank -= w;
            }
        }
        revert NoSelection();
    }

    /// Conditional full-support projection. Exclude the primary's entire account.
    function backup(bytes memory rows, bytes32[] memory accounts, uint256 primary, uint256 draw)
        internal
        pure
        returns (uint256)
    {
        uint256 allowed;
        bytes32 excluded = accounts[primary];
        for (uint256 i; i < accounts.length; ++i) {
            if (accounts[i] != excluded) allowed += weight(rows, i);
        }
        if (allowed == 0) revert NoSelection();
        uint256 rank = draw % allowed;
        for (uint256 i; i < accounts.length; ++i) {
            if (accounts[i] == excluded) continue;
            uint256 w = weight(rows, i);
            if (rank < w) return i;
            unchecked {
                rank -= w;
            }
        }
        revert NoSelection();
    }
}

/// Private measurement. It verifies no signatures and authorizes no history.
contract EpochDraw {
    struct Winner {
        uint32 position;
        bytes32 keyId;
        bytes32 account;
    }

    error WrongWindow();
    error WrongSlot();
    error AlreadyBound();
    error MissingOrder();

    bytes32 public immutable network;
    bytes32 public immutable seed;
    bytes32 public immutable rosterRoot;
    R20Weights private immutable table;
    address private immutable book;
    uint256 private immutable n;
    uint256 private immutable total;
    address private saved;

    constructor(AccountBinding binding, bytes32 codeHash) {
        if (block.chainid != 31337 || address(binding).codehash != codeHash || !binding.pairs()) revert WrongWindow();
        rosterRoot = binding.boundRoot();
        if (rosterRoot == 0 || binding.window().authorized(20747) != rosterRoot) revert WrongWindow();
        ISeed prefix = ISeed(address(binding.window()));
        network = prefix.network();
        seed = prefix.initialSeed(36);
        book = binding.window().book();
        table = binding.weights();
        (uint32 count, uint64 w, uint64 x, uint64 f) = table.totals(20747);
        if (count == 0 || count > 4096 || w == 0 || x != w || f != 0 || seed == 0 || network == 0) {
            revert WrongWindow();
        }
        n = count;
        total = w;
    }

    function _read(uint256 i) private view returns (Winner memory hit) {
        if (i >= n) revert WrongSlot();
        (address page,) = OldRows.chunk(book, i / 128 * 128, n);
        bytes32 key;
        bytes32 account;
        assembly ("memory-safe") {
            let row := add(1, mul(mod(i, 128), 169))
            extcodecopy(page, 0, row, 32)
            key := mload(0)
            extcodecopy(page, 0, add(row, 41), 32)
            account := mload(0)
        }
        hit = Winner(uint32(i), key, account);
    }

    function _rank(uint256 slot) private view returns (uint256) {
        return uint256(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, slot, seed))) % total;
    }

    function one(uint64 slot) external view returns (Winner memory) {
        if (slot < 288 || slot >= 296) revert WrongSlot();
        return _read(Weighted.linear(table.packed(20747), n, _rank(slot)));
    }

    function eight(bool usePrefix) external view returns (Winner[8] memory hits) {
        bytes memory rows = table.packed(20747);
        uint256[] memory sums;
        if (usePrefix) sums = Weighted.cumulative(rows, n);
        for (uint256 i; i < 8; ++i) {
            uint256 rank = _rank(288 + i);
            hits[i] = _read(usePrefix ? Weighted.upper(sums, rank) : Weighted.linear(rows, n, rank));
        }
    }

    function merged() external view returns (Winner[8] memory hits) {
        uint256[8] memory ranks;
        for (uint256 i; i < 8; ++i) {
            ranks[i] = _rank(288 + i);
        }
        uint256[8] memory positions = Weighted.merge(table.packed(20747), n, ranks);
        for (uint256 i; i < 8; ++i) {
            hits[i] = _read(positions[i]);
        }
    }

    function _accounts() private view returns (bytes32[] memory accounts) {
        accounts = new bytes32[](n);
        for (uint256 i; i < n; i += 128) {
            (address page, uint256 len) = OldRows.chunk(book, i, n);
            assembly ("memory-safe") {
                let dst := add(add(accounts, 32), mul(i, 32))
                let end := add(dst, mul(len, 32))
                for { let pos := 42 } lt(dst, end) { pos := add(pos, 169) } {
                    extcodecopy(page, dst, pos, 32)
                    dst := add(dst, 32)
                }
            }
        }
    }

    /// Only the projected Rule 4 branch below uses account order.
    function bindOrder(bytes calldata order) external {
        if (saved != address(0)) revert AlreadyBound();
        Weighted.verify(order, _accounts());
        bytes memory page = bytes.concat(hex"00", order);
        address created = address(new R20Page(page));
        if (created.codehash != keccak256(page)) revert MissingOrder();
        saved = created;
    }

    function hypothetical(bytes calldata order) external view returns (Winner memory, Winner memory) {
        bytes32[] memory accounts = _accounts();
        bytes memory checked = order;
        Weighted.verify(checked, accounts);
        return _project(checked, accounts);
    }

    function hypotheticalCached() external view returns (Winner memory, Winner memory) {
        address source = saved;
        if (source == address(0)) revert MissingOrder();
        bytes memory order = new bytes(2 * n);
        assembly ("memory-safe") { extcodecopy(source, add(order, 32), 1, mload(order)) }
        return _project(order, _accounts());
    }

    function _project(bytes memory order, bytes32[] memory accounts)
        private
        view
        returns (Winner memory, Winner memory)
    {
        bytes memory rows = table.packed(20747);
        bytes32 offset = keccak256(abi.encode(keccak256("6529.ChainRosterSlot.v1"), network));
        uint64 point = uint64(uint256(36 / 4) * 0x9e3779b97f4a7c15 + uint64(bytes8(offset)));
        uint256 primary = Weighted.roster(order, rows, total * point >> 64);
        uint256 draw = uint256(keccak256(abi.encode(keccak256("6529.ChainBackupProposer.v1"), network, 289, seed)));
        uint256 backup = Weighted.backup(rows, accounts, primary, draw);
        return (_read(primary), _read(backup));
    }
}
