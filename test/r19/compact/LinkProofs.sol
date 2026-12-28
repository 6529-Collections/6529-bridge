// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {NativeHistory} from "../state/NativeHistory.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";

/// Pure opening checks only. The caller must still authenticate the endorsed
/// checkpoint by the native votes that actually justified it.
contract LinkProofs {
    error BadOpening();

    struct Base {
        Ffg.State ffg;
        bytes32 seed;
        bytes32 nextSeed;
        bytes32 mix;
        bytes32 previousSeed;
        bytes32 target;
        uint32 seen;
        uint8 seenSize;
        uint32[5] prior;
        uint8[5] size;
    }

    function _thirdRule() internal pure virtual returns (uint64) {
        return 72;
    }

    function _get32(bytes32 root, uint16 family, uint64 epoch, bytes calldata proof)
        private
        pure
        returns (bytes32 result)
    {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(family, epoch), proof);
        if (v.length != 36 || bytes4(v) != bytes4(abi.encodePacked(family, uint16(1)))) revert BadOpening();
        result = bytes32(v[4:]);
        if (result == 0) revert BadOpening();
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

    function _seen(bytes32 root, uint64 epoch, bytes calldata proof) private pure returns (uint32 bits, uint8 size) {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(uint16(0x0c19), epoch), proof);
        if (v.length == 0) return (0, 0);
        if (v.length <= 8 || v.length > 12 || bytes4(v) != 0x0c190001 || uint32(bytes4(v[4:])) != v.length - 8) {
            revert BadOpening();
        }
        // Range 9..12 above limits size to 1..4.
        // forge-lint: disable-next-line(unsafe-typecast)
        size = uint8(v.length - 8);
        for (uint8 i; i < size; ++i) {
            bits |= uint32(uint8(v[8 + i])) << (8 * i);
        }
    }

    function base(
        FinalizedState calldata old,
        FinalizedState calldata selected,
        StateFields calldata fields,
        bytes calldata ancestry,
        bytes32 root,
        uint64 epoch,
        bytes[] calldata proofs
    ) external pure returns (Base memory info) {
        if (epoch < 4 || proofs.length != (epoch >= _thirdRule() ? 14 : 9)) revert BadOpening();
        if (!NativeHistory.verify(old, selected, fields, ancestry)) revert BadOpening();
        // The endorsed epoch starts at T. These proofs open its parent P.
        // P has seen the previous epoch's votes, but has not realized
        // E yet. The effect of the transition and T's body is checked below.
        info.ffg = _ffg(root, proofs[0]);
        if (
            info.ffg.current.epoch != selected.epoch || info.ffg.current.root != selected.blockRoot
                || info.ffg.finalized.epoch >= selected.epoch || (info.ffg.bits & 1) == 0
                || _get32(root, 0x0c18, epoch - 2, proofs[1]) != selected.blockRoot
        ) revert BadOpening();
        info.target = _get32(root, 0x0c18, epoch - 1, proofs[2]);
        (info.seen, info.seenSize) = _seen(root, epoch - 1, proofs[3]);
        info.previousSeed = _get32(root, 0x0c11, epoch - 3, proofs[4]);
        info.seed = _get32(root, 0x0c11, epoch - 2, proofs[5]);
        info.nextSeed = _get32(root, 0x0c11, epoch - 1, proofs[6]);
        info.mix = info.nextSeed;
        if (epoch >= _thirdRule()) {
            for (uint64 i; i < 5; ++i) {
                (info.prior[i], info.size[i]) = _seen(root, epoch - 7 + i, proofs[9 + i]);
            }
        }
    }

    function realized(bytes32 root, bytes calldata proof, Ffg.State calldata calculated) external pure {
        bytes calldata v = StateProof.verify(root, hex"0c1a", proof);
        if (keccak256(v) != keccak256(Ffg.encode(calculated))) revert BadOpening();
    }
}
