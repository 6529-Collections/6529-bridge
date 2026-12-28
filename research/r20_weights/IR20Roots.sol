// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// The pinned provider must expose only previously authenticated, immutable day records.
interface IR20Roots {
    function bootstrap() external view returns (bytes32);

    function table(uint32 day)
        external
        view
        returns (bytes32 keysHash, bytes32 weightsHash, uint32 count, uint64 w, uint64 x, uint64 f);
}
