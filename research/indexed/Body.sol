// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../src/StateV2.sol";
import {Outbox as List} from "../../src/Outbox.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";

/// Trial 07 uses a single exact ChainVote per block. The 511 or 512
/// members always require a bitmap under the SHV2 encoding rule. No
/// alternate sparse encoding, second statement or multiplicity is allowed.
library Body {
    error WrongShape();

    struct Frame {
        StateFields state;
        uint32 proposer;
        bytes32 proposerId;
        bytes32 opening;
        bytes32 proposal;
        bytes32[] nodes;
        bytes finality;
    }

    function _section(uint16 kind, bytes32 item) private pure returns (bytes32) {
        bytes32 leaf = keccak256(abi.encode(keccak256("6529.BodyItem.v1"), kind, item));
        bytes32 tree = keccak256(abi.encode(keccak256("6529.BodySection.v1"), uint64(1), leaf));
        return keccak256(abi.encode(keccak256("6529.BodySectionLeaf.v1"), kind, tree));
    }

    function header(Frame calldata f, Wire.Context memory c, uint256 count) internal pure returns (bytes32) {
        uint64 duty = f.state.height - 1;
        if (count != (duty == 311 ? 511 : 512)) revert WrongShape();
        bytes memory item = abi.encodePacked(
            bytes4("SHV2"),
            duty,
            c.parent,
            c.source.epoch,
            c.source.root,
            duty / 8,
            c.target,
            f.state.rosterRoot,
            uint16(count)
        );
        if(item.length!=158) revert WrongShape();
        return keccak256(item);
    }

    function body(Frame calldata f, Wire.Context memory c) internal pure returns(bytes32) {
        if(f.nodes.length!=3 || f.nodes[2]==0) revert WrongShape();
        // The selector verifies this exact item's canonical prefix and mask.
        bytes32 top = List.node(_section(1, keccak256(Wire.context(f.state, c))), _section(3, f.nodes[2]));
        return keccak256(abi.encode(keccak256("6529.BodyRoot.v1"), uint64(2), top));
    }

    // The proof checks native leaves and promotions, and the signed header commits to the result.
    function _descriptor(Frame calldata f, bytes32 bind) private pure returns (bytes32) {
        uint count=f.state.height==312?512:513;
        // Native sidecar top and ordered proof subtree digest are both
        // bound to this frame's selector statement, including its exact count.
        if(f.nodes.length!=3 || f.nodes[0]==0 || f.nodes[1]==0) revert WrongShape();
        bytes32 top=f.nodes[0];
        bytes32 tree = keccak256(abi.encode(keccak256("6529.NativeShsSignatures.v1"), count, top));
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
        uint32 length = 8 + 2 * 6 + (4 + 128) + (4 + 4 + 152 + 2 + 512);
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
