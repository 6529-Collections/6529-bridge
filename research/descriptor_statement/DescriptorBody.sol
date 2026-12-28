// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../src/StateV2.sol";
import {Outbox as List} from "../../src/Outbox.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";

/// Expected input for the nine frames in the grouped experimental projection.
/// The proposed descriptor and detached signature hash are UNVERIFIED here.
library DescriptorBody {
    error WrongGroup();

    struct Frame {
        StateFields state;
        uint32 proposer;
        bytes32 opening;
        bytes32 descriptor;
        bytes32 proposalHash;
        uint32[] voters;
        bytes finality;
    }

    struct Row {
        uint64 slot;
        uint32 count;
        bytes32 context;
        bytes32 descriptor;
        bytes32 proposalHash;
        bytes32 duties;
    }

    function digest(Row[9] memory rows) internal pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.Pilot.DescriptorFrames.v1"), uint256(9), rows));
    }

    function _section(uint16 kind, bytes memory item) private pure returns (bytes32) {
        bytes32 leaf = keccak256(abi.encode(keccak256("6529.BodyItem.v1"), kind, keccak256(item)));
        bytes32 tree = keccak256(abi.encode(keccak256("6529.BodySection.v1"), uint64(1), leaf));
        return keccak256(abi.encode(keccak256("6529.BodySectionLeaf.v1"), kind, tree));
    }

    // A complete committee per slot except the last committee of e38. The
    // positive indices must be the ones assigned under the independent draw.
    function _bitmap(Frame calldata f, bytes memory seen) private pure returns (bytes memory mask) {
        uint32 size = uint32(seen.length);
        if (size == 0 || f.voters.length != (f.state.height == 312 ? size - 1 : size)) revert WrongGroup();
        mask = new bytes(size);
        for (uint256 i; i < f.voters.length; ++i) {
            uint32 index = f.voters[i];
            if (index >= size * 8 || (i > 0 && index <= f.voters[i - 1])) revert WrongGroup();
            uint32 offset = index / 8;
            bytes1 bit = bytes1(uint8(1) << uint8(index % 8));
            if (seen[offset] & bit != 0) revert WrongGroup();
            seen[offset] |= bit;
            mask[offset] |= bit;
        }
        if (f.state.height == 312) {
            bool missed;
            for (uint32 i; i < f.voters[0]; ++i) {
                if ((uint8(seen[i / 8]) >> uint8(i % 8)) & 1 == 0) missed = true;
            }
            if (!missed) revert WrongGroup();
        } else if (f.state.height == 320) {
            for (uint256 i; i < size; ++i) {
                if (seen[i] != 0xff) revert WrongGroup();
            }
        }
    }

    function build(Frame calldata f, Wire.Context memory c, bytes memory seen)
        internal
        pure
        returns (bytes32 head, bytes32 bind, bytes memory ctx)
    {
        if (f.proposalHash == 0 || f.descriptor == 0 || f.opening == 0) revert WrongGroup();
        uint64 slot = f.state.height;
        uint64 duty = slot - 1;
        bytes memory item = abi.encodePacked(
            bytes4("SHV2"),
            duty,
            c.parent,
            c.source.epoch,
            c.source.root,
            duty / 8,
            c.target,
            f.state.rosterRoot,
            uint16(f.voters.length),
            _bitmap(f, seen)
        );
        ctx = Wire.context(f.state, c);
        bytes32 top = List.node(_section(1, ctx), _section(3, item));
        bytes32 body = keccak256(abi.encode(keccak256("6529.BodyRoot.v1"), uint64(2), top));
        bind = keccak256(
            abi.encode(keccak256("6529.TrialSidecarContext.v1"), c.manifest, c.parent, slot, f.proposer, body)
        );
        bytes32 reveal = keccak256(abi.encodePacked(f.opening, f.descriptor, c.manifest));
        bytes32 empty = keccak256(abi.encode(keccak256("6529.TxResults.v1"), uint64(0), bytes32(0)));
        bytes32 lanes = keccak256(
            abi.encodePacked(
                uint32(2), uint8(1), uint64(0), uint128(0x9184e72a0000), uint8(2), uint64(0), uint128(0x174876e8000)
            )
        );
        uint32 length = uint32(8 + 2 * 6 + 4 + ctx.length + 4 + item.length);
        bytes32 fields = keccak256(
            abi.encode(
                keccak256("6529.BlockHeaderFields.v1"),
                f.state.networkId,
                f.state.ruleVersion,
                slot,
                slot,
                c.parent,
                c.proposerId,
                reveal,
                body,
                empty,
                length,
                uint16(1),
                lanes
            )
        );
        head = Wire.blockRoot(f.state, fields);
    }
}
