// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {NativeHistory} from "../state/NativeHistory.sol";

/// Rule 1 only. All keys in the authenticated native roster have unit weight
/// and full activity. The caller checks the header, schedule and signed suffix.
contract UnitOpenings {
    error BadOpening();

    constructor() {
        if (block.chainid != 31337) revert BadOpening();
    }

    struct Base {
        Ffg.State ffg;
        bytes32 previous;
        bytes32[3] seeds;
        bytes seen;
    }

    function _point(bytes calldata v) private pure returns (Ffg.Point memory) {
        return Ffg.Point(uint64(bytes8(v)), bytes32(v[8:]));
    }

    function _ffg(bytes32 root, bytes calldata proof) private pure returns (Ffg.State memory s) {
        bytes calldata v = StateProof.verify(root, hex"0c1a", proof);
        if (v.length != 149 || bytes4(v) != 0x0c1a0001 || uint8(v[4]) >= 16) revert BadOpening();
        s.bits = uint8(v[4]);
        s.previous = _point(v[5:]);
        s.current = _point(v[45:]);
        s.finalized = _point(v[85:]);
        s.previousWeight = uint64(bytes8(v[125:]));
        s.currentWeight = uint64(bytes8(v[133:]));
        s.oldestEpoch = uint64(bytes8(v[141:]));
    }

    function _word(bytes32 root, uint16 family, uint64 epoch, bytes calldata proof)
        private
        pure
        returns (bytes32 result)
    {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(family, epoch), proof);
        if (v.length != 36 || bytes4(v) != bytes4(abi.encodePacked(family, uint16(1)))) revert BadOpening();
        result = bytes32(v[4:]);
        if (result == 0) revert BadOpening();
    }

    function _participation(bytes32 root, uint64 epoch, bytes calldata proof, uint32 count, uint64 credited)
        private
        pure
        returns (bytes calldata seen)
    {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(uint16(0x0c19), epoch), proof);
        uint256 size = (uint256(count) + 7) / 8;
        if (v.length != size + 8 || bytes4(v) != 0x0c190001 || uint32(bytes4(v[4:])) != size) revert BadOpening();
        seen = v[8:];
        if (count % 8 != 0 && uint8(seen[size - 1]) >> (count % 8) != 0) revert BadOpening();
        uint256 included;
        // An authenticated tally can be lower than participation. Native
        // first inclusion consumes the bit even when a vote earns no credit.
        for (uint256 i; i < size; ++i) {
            uint256 x = uint8(seen[i]);
            x -= (x >> 1) & 0x55;
            x = (x & 0x33) + ((x >> 2) & 0x33);
            included += (x + (x >> 4)) & 0x0f;
        }
        if (credited > included) revert BadOpening();
    }

    function base(
        FinalizedState calldata old,
        FinalizedState calldata selected,
        StateFields calldata selectedFields,
        FinalizedState calldata parent,
        StateFields calldata parentFields,
        bytes[2] calldata ancestry,
        bytes[8] calldata proofs,
        uint32 count
    ) external pure returns (Base memory b) {
        if (
            selected.epoch != 6 || parent.epoch != 7 || count == 0
                || !NativeHistory.verify(old, selected, selectedFields, ancestry[0])
                || !NativeHistory.verify(selected, parent, parentFields, ancestry[1])
        ) revert BadOpening();
        bytes32 root = parent.blockRoot;
        b.ffg = _ffg(root, proofs[0]);
        if (
            b.ffg.oldestEpoch > 6 || b.ffg.finalized.epoch >= 6
                || _word(root, 0x0c18, 6, proofs[1]) != selected.blockRoot
        ) revert BadOpening();
        b.previous = _word(root, 0x0c18, 7, proofs[2]);
        b.seen = _participation(root, 7, proofs[3], count, b.ffg.currentWeight);
        for (uint64 i; i < 3; ++i) {
            b.seeds[i] = _word(root, 0x0c11, 5 + i, proofs[4 + i]);
        }
        _participation(root, 6, proofs[7], count, b.ffg.previousWeight);
    }

    function realized(bytes32 root, bytes calldata proof, Ffg.State calldata calculated) external pure {
        bytes calldata v = StateProof.verify(root, hex"0c1a", proof);
        if (keccak256(v) != keccak256(Ffg.encode(calculated))) revert BadOpening();
    }
}
