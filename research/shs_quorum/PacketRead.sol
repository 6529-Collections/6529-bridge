// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {LinkPacket} from "../link_packing/LinkPacket.sol";
import {QuorumRead} from "./QuorumRead.sol";

/// @notice One fixed transport layout. Direct and proof-assisted readers are
/// separate preselected deployments, each with its own authenticated head.
contract PacketRead {
    error WrongEnvelope();

    QuorumRead public immutable app;
    bool public immutable needsProof;

    constructor(QuorumRead app_, bool withProof) {
        if (block.chainid != 31337 || app_.bridge().latest().verifierVersion != (withProof ? 4 : 3)) {
            revert WrongEnvelope();
        }
        app = app_;
        needsProof = withProof;
    }

    function deliver(bytes calldata packet, bytes calldata proof, int128 expectedScore, uint64 expectedRaters)
        external
        returns (bytes32 root, int128 score, uint64 raters)
    {
        if ((proof.length != 0) != needsProof || proof.length > 131072) revert WrongEnvelope();
        (bytes memory evidence, bytes memory nic) = LinkPacket.decode(packet);
        if (needsProof) evidence = _pair(evidence, proof);
        return app.deliver(evidence, nic, expectedScore, expectedRaters);
    }

    /// Change abi.encode(link) into abi.encode(link,proof). Copy the Link
    /// tuple verbatim. QuorumLink checks the canonical bytes of both fields.
    function _pair(bytes memory single, bytes calldata proof) private pure returns (bytes memory both) {
        if (single.length != LinkPacket.EVIDENCE_BYTES || bytes32(single) != bytes32(uint256(32))) {
            revert WrongEnvelope();
        }
        uint256 second = 32 + single.length;
        both = new bytes(second + 32 + ((proof.length + 31) & ~uint256(31)));
        assembly ("memory-safe") {
            let start := add(both, 32)
            mstore(start, 64)
            mstore(add(start, 32), second)
            mcopy(add(start, 64), add(single, 64), sub(second, 64))
            mstore(add(start, second), proof.length)
            calldatacopy(add(add(start, second), 32), proof.offset, proof.length)
        }
    }
}
