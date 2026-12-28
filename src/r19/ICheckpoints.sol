// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// Observations refer to one 6529 block, identified by its native block root.
/// Implementations must revert for unknown roots and networks. Times are Unix seconds.
/// A fixture implementation demonstrates consumer behavior only.
interface ICheckpoints {
    function checkpoint(bytes32 blockRoot)
        external
        view
        returns (bytes32 network, bytes32 outboxRoot, uint64 height, uint64 sourceTime, uint64 finalAt);

    function latest(bytes32 network) external view returns (bytes32 blockRoot);
}
