// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// A finalized 6529chain block and the commitments needed by its consumers.
/// nativeTimeMs is the block's own time. It is not the Ethereum receipt time.
struct FinalizedState {
    bytes32 network;
    bytes32 blockRoot;
    bytes32 stateRoot;
    uint64 epoch;
    uint64 slot;
    uint64 height;
    uint64 nativeTimeMs;
    uint32 rule;
    bytes32 scheduleRoot;
    bytes32 rosterRoot;
    bytes32 continuation;
    uint32 verifierVersion;
}

/// The application pins this address and bootstrap independently of the relay.
/// The verifier has no reward or application freshness policy.
interface IStateBridge {
    event Advanced(bytes32 indexed blockRoot, uint64 indexed height, bytes32 stateRoot, uint64 nativeTimeMs);
    function bootstrap() external view returns (bytes32);
    function latest() external view returns (FinalizedState memory);
    function advance(bytes calldata evidence) external returns (FinalizedState memory);
}
