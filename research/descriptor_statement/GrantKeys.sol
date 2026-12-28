// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {DescriptorKeys} from "../descriptor_speed/DescriptorKeys.sol";

/// Build the public inputs for a *different* guest, one that reconstructs
/// the ordered, authenticated grant and all per-voter messages inside the proof.
/// There is no signature verifier or state publication in this reader.
contract GrantKeys is DescriptorKeys {
    bytes32 public immutable assignmentPin;

    constructor(address roles, uint32 size) DescriptorKeys(roles, size) {
        (bytes32 pin,) = _tables();
        assignmentPin = pin;
    }

    function frame(Context calldata c, uint32[] calldata voters)
        external
        view
        override
        returns (bytes32 digest, uint64 totalWeight)
    {
        bytes32 primary = _validateFrame(c, voters);
        (bytes32 assignment, address[] memory tables) = _tables();
        address page = tables[c.proposer / 100];
        uint256 offset = 1 + 184 * (c.proposer % 100);
        bytes32 registered;
        assembly ("memory-safe") {
            extcodecopy(page, 0, offset, 32)
            registered := mload(0)
        }
        if (assignment != assignmentPin || registered != primary) revert BadSigner();
        address[] memory pages = _weightPages(count);
        for (uint256 i; i < voters.length; ++i) {
            totalWeight += _weight(pages, voters[i]);
        }
        bytes32 proposal = keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), network, c.slot, c.root));
        bytes32 randao = keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), network, c.slot / 8));
        uint64 duty = c.slot - 1;
        bytes32 vote = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"),
                network,
                duty,
                c.parent,
                c.sourceEpoch,
                c.source,
                duty / 8,
                c.target,
                roster
            )
        );
        digest = keccak256(
            abi.encode(
                keccak256("6529.Pilot.DutyGroup.v1"), c.proposer, proposal, randao, vote, keccak256(abi.encode(voters))
            )
        );
    }
}
