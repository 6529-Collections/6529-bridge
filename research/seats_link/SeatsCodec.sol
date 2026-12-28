// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../src/StateV2.sol";
import {Outbox as List} from "../../src/Outbox.sol";
import {NativeShsPieces} from "../../test/r19/shs/NativeShsPieces.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";

/// The fixed 64-seat projection has exactly two sections, CONTEXT and
/// VOTES. Each item names one voter on the previous slot's parent, source
/// and target. Each voter supplies one signature in the same order.
library SeatsCodec {
    error WrongShape();

    struct Frame {
        StateFields state;
        uint32 proposer;
        bytes32 opening;
        bytes proposal;
        bytes randao;
        uint32[] voters;
        bytes[] votes;
        bytes finality;
    }

    function _item(uint16 kind, bytes memory item) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.BodyItem.v1"), kind, keccak256(item)));
    }

    function _section(uint16 kind, uint32 count, bytes32 top) private pure returns (bytes32) {
        bytes32 tree = keccak256(abi.encode(keccak256("6529.BodySection.v1"), count, top));
        return keccak256(abi.encode(keccak256("6529.BodySectionLeaf.v1"), kind, tree));
    }

    function _body(Frame calldata f, Wire.Context memory c, bytes memory ctx)
        private
        pure
        returns (bytes32 body, uint32 length)
    {
        uint256 n = f.voters.length;
        if (n != f.votes.length || (n != 7 && n != 8)) revert WrongShape();
        uint64 duty = f.state.height - 1;
        bytes memory input =
            abi.encodePacked(duty, c.parent, c.source.epoch, c.source.root, duty / 8, c.target, f.state.rosterRoot);
        bytes32[] memory nodes = new bytes32[](n);
        for (uint256 i; i < n; ++i) {
            nodes[i] = _item(3, abi.encodePacked(bytes4("SHV1"), f.voters[i], input));
        }
        for (uint256 size = n; size > 1; size = (size + 1) / 2) {
            for (uint256 i; i < size; i += 2) {
                nodes[i / 2] = i + 1 == size ? nodes[i] : List.node(nodes[i], nodes[i + 1]);
            }
        }
        bytes32 top = List.node(_section(1, 1, _item(1, ctx)), _section(3, uint32(n), nodes[0]));
        body = keccak256(abi.encode(keccak256("6529.BodyRoot.v1"), uint64(2), top));
        // CE header 8, two section headers 12, context 132, then
        // 4 bytes of length, SHV1, index and the 152-byte input per vote.
        length = 152 + 164 * uint32(n);
    }

    function _reveal(Frame calldata f, Wire.Context memory c, bytes32 body) private pure returns (bytes32) {
        bytes32 bind = keccak256(
            abi.encode(keccak256("6529.TrialSidecarContext.v1"), c.manifest, c.parent, f.state.height, f.proposer, body)
        );
        uint32 count = uint32(f.votes.length + 1);
        bytes[] memory signatures = new bytes[](count);
        signatures[0] = f.randao;
        for (uint256 i = 1; i < count; ++i) {
            signatures[i] = f.votes[i - 1];
        }
        bytes32 descriptor = NativeShsPieces.commitment(bind, count, signatures);
        return keccak256(abi.encodePacked(f.opening, descriptor, c.manifest));
    }

    /// As in TrialCodec, the idle resource lanes are fixed and TXS is absent.
    function root(Frame calldata f, Wire.Context memory c, bytes memory ctx) internal pure returns (bytes32) {
        (bytes32 body, uint32 length) = _body(f, c, ctx);
        bytes32 empty = keccak256(abi.encode(keccak256("6529.TxResults.v1"), uint64(0), bytes32(0)));
        bytes32 lanes = keccak256(
            abi.encodePacked(
                uint32(2), uint8(1), uint64(0), uint128(0x9184e72a0000), uint8(2), uint64(0), uint128(0x174876e8000)
            )
        );
        bytes32 fields = keccak256(
            abi.encode(
                keccak256("6529.BlockHeaderFields.v1"),
                f.state.networkId,
                f.state.ruleVersion,
                f.state.height,
                f.state.height,
                c.parent,
                c.proposerId,
                _reveal(f, c, body),
                body,
                empty,
                length,
                uint16(1),
                lanes
            )
        );
        return Wire.blockRoot(f.state, fields);
    }
}
