// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {NativeHistory} from "../state/NativeHistory.sol";

/// Parent inputs for a realized checkpoint. The caller authenticates T by
/// replaying included native votes on the exact target with the old roster.
contract DelayOpenings {
    error BadOpening();

    struct Base {
        Ffg.State ffg;
        bytes32 prior;
        bytes32 current;
        bytes32[3] seeds;
        uint32[7] seen;
        uint8[7] size;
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

    function _participation(bytes32 root, uint64 e, bytes calldata proof)
        private
        pure
        returns (uint32 bits, uint8 size)
    {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(uint16(0x0c19), e), proof);
        if (v.length == 0) return (0, 0);
        if (v.length <= 8 || v.length > 12 || bytes4(v) != 0x0c190001 || uint32(bytes4(v[4:])) != v.length - 8) {
            revert BadOpening();
        }
        // One bit per key, at most 32 keys on this profile.
        // forge-lint: disable-next-line(unsafe-typecast)
        size = uint8(v.length - 8);
        for (uint8 i; i < size; ++i) {
            bits |= uint32(uint8(v[8 + i])) << (8 * i);
        }
    }

    /// P precedes the target T. Check both paths even when retention has
    /// removed the checkpoint key for E from P. Never treat P as final.
    function base(
        FinalizedState calldata old,
        FinalizedState calldata selected,
        StateFields calldata selectedFields,
        FinalizedState calldata parent,
        StateFields calldata parentFields,
        bytes[2] calldata ancestry,
        bytes[] calldata proofs
    ) external pure returns (Base memory b) {
        if (
            !NativeHistory.verify(old, selected, selectedFields, ancestry[0])
                || !NativeHistory.verify(selected, parent, parentFields, ancestry[1])
        ) revert BadOpening();
        uint64 t = parent.epoch + 1;
        if (t < 4 || proofs.length != (t < 720 ? 9 : 14)) revert BadOpening();
        bytes32 root = parent.blockRoot;
        b.ffg = _ffg(root, proofs[0]);
        if (b.ffg.oldestEpoch > t - 2 || b.ffg.finalized.epoch >= selected.epoch) revert BadOpening();
        b.prior = _word(root, 0x0c18, t - 2, proofs[1]);
        b.current = _word(root, 0x0c18, t - 1, proofs[2]);
        (b.seen[6], b.size[6]) = _participation(root, t - 1, proofs[3]);
        for (uint64 i; i < 3; ++i) {
            b.seeds[i] = _word(root, 0x0c11, t - 3 + i, proofs[4 + i]);
        }
        (b.seen[5], b.size[5]) = _participation(root, t - 2, proofs[7]);
        // If E is retained check the direct checkpoint, too. Before Rule 3
        // a delayed E can be older than the retention floor in P.
        if (selected.epoch == t - 2) {
            if (selected.blockRoot != b.prior || proofs[8].length != 0) revert BadOpening();
        } else if (selected.epoch >= b.ffg.oldestEpoch) {
            if (_word(root, 0x0c18, selected.epoch, proofs[8]) != selected.blockRoot) revert BadOpening();
        } else if (proofs[8].length != 0) {
            revert BadOpening();
        }
        if (t >= 720) {
            for (uint64 i; i < 5; ++i) {
                (b.seen[i], b.size[i]) = _participation(root, t - 7 + i, proofs[9 + i]);
            }
        }
    }

    function realized(bytes32 root, bytes calldata proof, Ffg.State calldata calculated) external pure {
        bytes calldata v = StateProof.verify(root, hex"0c1a", proof);
        if (keccak256(v) != keccak256(Ffg.encode(calculated))) revert BadOpening();
    }
}
