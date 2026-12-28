// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../src/StateV2.sol";
import {Outbox as List} from "../../src/Outbox.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";

/// Trial 05 uses a single exact ChainVote per block. The 124 or 125
/// members always require a bitmap under the SHV2 encoding rule. No
/// alternate sparse encoding, second statement or multiplicity is allowed.
library ThousandCodec {
    error WrongShape();

    struct Frame {
        StateFields state;
        uint32 proposer;
        bytes32 opening;
        bytes proposal;
        bytes randao;
        uint32[] voters;
        bytes32[] hashes;
        bytes finality;
    }

    function mark(bytes memory mask, uint32 index) internal pure {
        if (index >= 1000) revert WrongShape();
        bytes1 bit = bytes1(uint8(1) << uint8(index % 8));
        if (mask[index / 8] & bit != 0) revert WrongShape();
        mask[index / 8] |= bit;
    }

    function _section(uint16 kind, bytes memory item) private pure returns (bytes32) {
        bytes32 leaf = keccak256(abi.encode(keccak256("6529.BodyItem.v1"), kind, keccak256(item)));
        bytes32 tree = keccak256(abi.encode(keccak256("6529.BodySection.v1"), uint64(1), leaf));
        return keccak256(abi.encode(keccak256("6529.BodySectionLeaf.v1"), kind, tree));
    }

    function body(Frame calldata f, Wire.Context memory c) internal pure returns (bytes32) {
        uint64 duty = f.state.height - 1;
        uint256 count = f.voters.length;
        if (count != (duty == 311 ? 124 : 125) || f.hashes.length != count) revert WrongShape();
        bytes memory mask = new bytes(125);
        for (uint256 i; i < count; ++i) {
            if (i != 0 && f.voters[i - 1] >= f.voters[i]) revert WrongShape();
            mark(mask, f.voters[i]);
        }
        bytes memory item = abi.encodePacked(
            bytes4("SHV2"),
            duty,
            c.parent,
            c.source.epoch,
            c.source.root,
            duty / 8,
            c.target,
            f.state.rosterRoot,
            uint16(count),
            mask
        );
        bytes32 top = List.node(_section(1, Wire.context(f.state, c)), _section(3, item));
        return keccak256(abi.encode(keccak256("6529.BodyRoot.v1"), uint64(2), top));
    }

    /// Same ordered commitment as NativeShsPieces with the detached
    /// signature hashes. Each raw vote still needs exact authentication
    /// before this block can serve as the parent of another frame.
    function _descriptor(Frame calldata f, bytes32 bind) private pure returns (bytes32) {
        uint256 count = f.hashes.length + 1;
        bytes32[] memory nodes = new bytes32[](count);
        for (uint256 i; i < count; ++i) {
            bytes32 digest = i == 0 ? keccak256(f.randao) : f.hashes[i - 1];
            nodes[i] = keccak256(abi.encode(keccak256("6529.NativeShsSignature.v1"), i, digest));
        }
        for (uint256 n = count; n > 1; n = (n + 1) / 2) {
            for (uint256 i; i < n; i += 2) {
                nodes[i / 2] = i + 1 == n ? nodes[i] : List.node(nodes[i], nodes[i + 1]);
            }
        }
        bytes32 tree = keccak256(abi.encode(keccak256("6529.NativeShsSignatures.v1"), count, nodes[0]));
        return keccak256(abi.encode(keccak256("6529.NativeShsSidecar.v1"), uint8(1), bind, count, count * 2264, tree));
    }

    function root(Frame calldata f, Wire.Context memory c) internal pure returns (bytes32) {
        bytes32 bodyRoot = body(f, c);
        bytes32 bind = keccak256(
            abi.encode(
                keccak256("6529.TrialSidecarContext.v1"), c.manifest, c.parent, f.state.height, f.proposer, bodyRoot
            )
        );
        bytes32 reveal = keccak256(abi.encodePacked(f.opening, _descriptor(f, bind), c.manifest));
        bytes32 empty = keccak256(abi.encode(keccak256("6529.TxResults.v1"), uint64(0), bytes32(0)));
        bytes32 lanes = keccak256(
            abi.encodePacked(
                uint32(2), uint8(1), uint64(0), uint128(0x9184e72a0000), uint8(2), uint64(0), uint128(0x174876e8000)
            )
        );
        // 8-byte CE header, two section headers, context, one grouped vote.
        uint32 length = 8 + 2 * 6 + (4 + 128) + (4 + 4 + 152 + 2 + 125);
        bytes32 fields = keccak256(
            abi.encode(
                keccak256("6529.BlockHeaderFields.v1"),
                f.state.networkId,
                f.state.ruleVersion,
                f.state.height,
                f.state.height,
                c.parent,
                c.proposerId,
                reveal,
                bodyRoot,
                empty,
                length,
                uint16(1),
                lanes
            )
        );
        return Wire.blockRoot(f.state, fields);
    }
}
