// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox as List} from "../../../src/Outbox.sol";

/// @notice Idle-block TxHistory.v2 continuation for the 300-second trial.
/// @dev The caller authenticates the starting commitment and each parent,
/// checks the signed context, proposer and mix, and enforces an empty TXS
/// section. No signatures, execution or finality are verified here.
library TrialHistory {
    struct Frontier {
        uint64 height;
        bytes32[10] peaks;
    }

    error BadFrontier();
    error BadContext();

    /// The native ListAcc frontier is ordered largest subtree first.
    /// In memory, level i stores a peak of size 2**i if bit i of height is set.
    function open(uint64 height, bytes32 expectedHistory, bytes32[] memory peaks)
        internal
        pure
        returns (Frontier memory f)
    {
        return _open(height, expectedHistory, peaks, 575);
    }

    function openAt(uint64 height, bytes32 expectedHistory, bytes32[] memory peaks)
        internal
        pure
        returns (Frontier memory)
    {
        return _open(height, expectedHistory, peaks, 863);
    }

    function _open(uint64 height, bytes32 expectedHistory, bytes32[] memory peaks, uint64 last)
        private
        pure
        returns (Frontier memory f)
    {
        if (height < 287 || height > last) revert BadFrontier();
        f.height = height;
        uint256 n;
        for (uint256 i = 10; i != 0;) {
            --i;
            if ((height >> i) & 1 == 0) continue;
            if (n == peaks.length) revert BadFrontier();
            f.peaks[i] = peaks[n++];
        }
        if (n != peaks.length || _root(f, last) != expectedHistory) revert BadFrontier();
    }

    /// Mutates f in memory and returns the commitment for the new State.v2.
    function append(Frontier memory f, bytes32 expectedParent, bytes memory context)
        internal
        pure
        returns (bytes32 txHistoryAcc)
    {
        return _append(f, expectedParent, context, 575, 20747, 2);
    }

    function appendAt(Frontier memory f, bytes32 expectedParent, bytes memory context) internal pure returns (bytes32) {
        uint32 day = f.height < 575 ? 20747 : 20748;
        return _append(f, expectedParent, context, 863, day, day - 20745);
    }

    function _append(
        Frontier memory f,
        bytes32 expectedParent,
        bytes memory context,
        uint64 last,
        uint32 day,
        uint32 rule
    ) private pure returns (bytes32) {
        if (f.height < 287 || f.height >= last) revert BadFrontier();
        if (context.length != 128 || expectedParent == 0) revert BadContext();
        uint64 height = f.height + 1;
        uint64 nativeTimeMs = 20746 * 86400000 + height * 300000;
        (bytes32 clock, bytes32 parent) = abi.decode(context, (bytes32, bytes32));
        if (
            clock != bytes32(abi.encodePacked(height, nativeTimeMs, uint64(height / 8), day, rule))
                || parent != expectedParent
        ) revert BadContext();

        bytes32 empty = keccak256(abi.encode(keccak256("6529.BodySection.v1"), uint64(0), bytes32(0)));
        bytes32 leaf = keccak256(
            abi.encode(keccak256("6529.TxHistoryLeaf.v2"), height, nativeTimeMs, keccak256(context), empty, uint32(0))
        );
        uint256 level;
        while ((f.height >> level) & 1 != 0) {
            leaf = List.node(f.peaks[level], leaf);
            f.peaks[level] = 0;
            ++level;
        }
        f.peaks[level] = leaf;
        f.height = height;
        return _root(f, last);
    }

    /// P28 promotes an odd last child. Fold the smallest occupied level first.
    function root(Frontier memory f) internal pure returns (bytes32) {
        return _root(f, 575);
    }

    function rootAt(Frontier memory f) internal pure returns (bytes32) {
        return _root(f, 863);
    }

    function _root(Frontier memory f, uint64 last) private pure returns (bytes32) {
        if (f.height < 287 || f.height > last) revert BadFrontier();
        bool seen;
        bytes32 top;
        for (uint256 i; i < 10; ++i) {
            if ((f.height >> i) & 1 == 0) continue;
            top = seen ? List.node(f.peaks[i], top) : f.peaks[i];
            seen = true;
        }
        return keccak256(abi.encode(keccak256("6529.TxHistory.v2"), f.height, top));
    }
}
