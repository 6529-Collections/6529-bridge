// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {NativeShsPieces} from "./NativeShsPieces.sol";

/// The synthetic native envelope contains one mandatory context and
/// at most one vote from the previous slot. No transaction section,
/// late BLS vote, skipped slot, fallback proposal or unknown extension.
library TrialCodec {
    error WrongProjection();

    struct Prior {
        StateFields state;
        bytes32 fieldsHash;
    }

    struct Frame {
        StateFields state;
        uint32 proposer;
        bytes32 opening;
        bytes proposal;
        bytes randao;
        uint32 voter;
        bytes vote;
        bytes finality;
    }

    struct Context {
        bytes32 parent;
        bytes32 proposerId;
        bytes32 mix;
        bytes32 manifest;
        Ffg.Point source;
        bytes32 target;
    }

    function blockRoot(StateFields memory fields, bytes32 fieldsHash) internal pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), StateV2.hash(fields), fieldsHash));
    }

    function _section(uint16 kind, bytes memory item) private pure returns (bytes32) {
        bytes32 leaf = keccak256(abi.encode(keccak256("6529.BodyItem.v1"), kind, keccak256(item)));
        bytes32 top = keccak256(abi.encode(keccak256("6529.BodySection.v1"), uint64(1), leaf));
        return keccak256(abi.encode(keccak256("6529.BodySectionLeaf.v1"), kind, top));
    }

    function context(StateFields memory fields, Context memory c) internal pure returns (bytes memory) {
        return abi.encodePacked(
            fields.height, fields.nativeTime, fields.epoch, uint32(20747), uint32(2), c.parent, c.proposerId, c.mix
        );
    }

    /// The second SHS day activates Rule 3. Like the one-day projection,
    /// this clock requires a signed block in every slot.
    function contextAt(StateFields memory fields, Context memory c) internal pure returns (bytes memory) {
        uint32 day = fields.height < 576 ? 20747 : 20748;
        if (fields.height < 288 || fields.height >= 864 || fields.ruleVersion != day - 20745) revert WrongProjection();
        return abi.encodePacked(
            fields.height, fields.nativeTime, fields.epoch, day, fields.ruleVersion, c.parent, c.proposerId, c.mix
        );
    }

    function _body(Frame memory f, Context memory c, bytes memory ctx, bytes32 dutyRoster)
        private
        pure
        returns (bytes32 body, uint32 length)
    {
        bytes32 top = _section(1, ctx);
        if (f.vote.length != 0) {
            uint64 duty = f.state.height - 1;
            bytes memory item = abi.encodePacked(
                bytes4("SHV1"), f.voter, duty, c.parent, c.source.epoch, c.source.root, duty / 8, c.target, dutyRoster
            );
            top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), top, _section(3, item)));
            length = 316;
        } else {
            if (f.voter != 0) revert WrongProjection();
            length = 146;
        }
        body = keccak256(abi.encode(keccak256("6529.BodyRoot.v1"), length == 316 ? uint64(2) : uint64(1), top));
    }

    function _reveal(Frame memory f, Context memory c, bytes32 body) private pure returns (bytes32) {
        bytes32 bind = keccak256(
            abi.encode(keccak256("6529.TrialSidecarContext.v1"), c.manifest, c.parent, f.state.height, f.proposer, body)
        );
        uint32 count = f.vote.length == 0 ? 1 : 2;
        bytes[] memory signatures = new bytes[](count);
        signatures[0] = f.randao;
        if (count == 2) signatures[1] = f.vote;
        bytes32 descriptor = NativeShsPieces.commitment(bind, count, signatures);
        return keccak256(abi.encodePacked(f.opening, descriptor, c.manifest));
    }

    function root(Frame memory f, Context memory c, bytes memory ctx) internal pure returns (bytes32) {
        return _root(f, c, ctx, f.state.rosterRoot, 2);
    }

    /// The duty can precede the proposal's day. The caller supplies
    /// its authenticated list root, never a root from an unverified vote.
    function rootAt(Frame memory f, Context memory c, bytes memory ctx, bytes32 dutyRoster)
        internal
        pure
        returns (bytes32)
    {
        if (f.vote.length != 0 && dutyRoster == 0) revert WrongProjection();
        return _root(f, c, ctx, dutyRoster, f.state.ruleVersion);
    }

    function _root(Frame memory f, Context memory c, bytes memory ctx, bytes32 dutyRoster, uint32 rule)
        private
        pure
        returns (bytes32)
    {
        (bytes32 body, uint32 length) = _body(f, c, ctx, dutyRoster);
        bytes32 empty = keccak256(abi.encode(keccak256("6529.TxResults.v1"), uint64(0), bytes32(0)));
        // Frozen, idle lanes from the native Rule 2 projection. No resource
        // pricing transition or additional transaction is represented.
        bytes32 lanes = keccak256(
            abi.encodePacked(
                uint32(2), uint8(1), uint64(0), uint128(0x9184e72a0000), uint8(2), uint64(0), uint128(0x174876e8000)
            )
        );
        bytes32 fields = keccak256(
            abi.encode(
                keccak256("6529.BlockHeaderFields.v1"),
                f.state.networkId,
                rule,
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
        return blockRoot(f.state, fields);
    }
}
