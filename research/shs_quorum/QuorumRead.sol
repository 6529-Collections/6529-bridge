// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState, IStateBridge} from "../../test/r19/state/IStateBridge.sol";
import {StateFacts} from "../../test/r19/state/StateFacts.sol";

/// @notice A single historical direct-principal query on the private 02b profile.
/// The application picks the bridge and subject independently. No payment or age policy.
contract QuorumRead {
    error WrongClaim();

    IStateBridge public immutable bridge;
    StateFacts public immutable reader;
    bytes32 public constant SUBJECT = 0xc08bd623d2be33093dad3e6b4c9a76ae507231fe4d9c50a3b42930cf3aae5d9c;

    event Observed(bytes32 indexed root, bytes32 indexed principal, int128 score, uint64 raters);

    constructor(StateFacts r, bytes32 expectedPin) {
        if (block.chainid != 31337 || r.bootstrap() != expectedPin || r.bridge().bootstrap() != expectedPin) {
            revert WrongClaim();
        }
        reader = r;
        bridge = r.bridge();
    }

    function read(bytes32 blockRoot, bytes calldata nic) public view returns (int128 score, uint64 raters) {
        bytes memory key = abi.encodePacked(hex"070401", SUBJECT, uint8(2), bytes32(0));
        (bool member, bytes memory record) = reader.value(blockRoot, key, nic);
        if (!member || record.length != 28 || bytes4(record) != hex"07040001") revert WrongClaim();
        // Four-byte record tag followed by signed BE128 and unsigned BE64.
        uint256 row = uint256(bytes32(record));
        score = int128(uint128(row >> 96));
        raters = uint64(row >> 32);
    }

    function deliver(bytes calldata evidence, bytes calldata nic, int128 expectedScore, uint64 expectedRaters)
        external
        returns (bytes32 root, int128 score, uint64 raters)
    {
        FinalizedState memory result = bridge.advance(evidence);
        root = result.blockRoot;
        (score, raters) = read(root, nic);
        if (score != expectedScore || raters != expectedRaters) revert WrongClaim();
        emit Observed(root, SUBJECT, score, raters);
    }
}
