// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// @notice Native epoch processing for the eight-slot devnet, section 8.4.
/// @dev Mirrors chain-exec/src/consensus/ffg.rs at 4a1921b4. The caller
/// authenticates the starting state, parent chain, schedule, rosters, vote
/// inclusions and signatures. This arithmetic cannot authenticate any root.
library NativeFfg {
    error InvalidSlot();

    struct Point {
        uint64 epoch;
        bytes32 root;
    }

    struct State {
        uint8 bits;
        Point previous;
        Point current;
        Point finalized;
        uint64 previousWeight;
        uint64 currentWeight;
        uint64 oldestEpoch;
    }

    struct Weights {
        uint64 w;
        uint64 x;
        uint64 f;
        bool present;
    }

    struct Ranges {
        uint64 firstWritten;
        uint64 endWritten;
        uint64 firstProcessed;
        uint64 endProcessed;
    }

    function copyPoint(Point memory p) internal pure returns (Point memory) {
        return Point(p.epoch, p.root);
    }

    function copy(State memory s) internal pure returns (State memory) {
        return State(
            s.bits,
            copyPoint(s.previous),
            copyPoint(s.current),
            copyPoint(s.finalized),
            s.previousWeight,
            s.currentWeight,
            s.oldestEpoch
        );
    }

    /// Finality record v1. At genesis the all-zero default denotes an absent record.
    function encode(State memory s) internal pure returns (bytes memory) {
        return abi.encodePacked(
            hex"0c1a0001",
            s.bits,
            s.previous.epoch,
            s.previous.root,
            s.current.epoch,
            s.current.root,
            s.finalized.epoch,
            s.finalized.root,
            s.previousWeight,
            s.currentWeight,
            s.oldestEpoch
        );
    }

    /// A missing Roster record can never justify. On this schedule the
    /// finality fraction is 2/3 and the participation floor is 1/2.
    function justified(uint64 weight, Weights memory day) internal pure returns (bool) {
        if (!day.present) return false;
        uint256 active = uint256(day.x) * 2;
        // Rust uses saturating_sub. A validated roster already has F <= W.
        uint256 eligible = day.w > day.f ? day.w - day.f : 0;
        return uint256(weight) * 6 > 2 * (active > eligible ? active : eligible);
    }

    /// Mutates s. The caller records each key's first inclusion per vote epoch
    /// even when the target is absent or mismatched, the source is wrong, or
    /// the key is inactive. Pass only first-included active weight for an
    /// existing matching checkpoint. Multiplicity does not increase that weight.
    function count(State memory s, uint64 blockEpoch, uint64 voteEpoch, Point memory source, uint64 weight)
        internal
        pure
        returns (bool)
    {
        if (weight == 0) return false;
        if (voteEpoch == blockEpoch && source.epoch == s.current.epoch && source.root == s.current.root) {
            s.currentWeight += weight;
            return true;
        }
        if (
            blockEpoch > 0 && voteEpoch == blockEpoch - 1 && source.epoch == s.previous.epoch
                && source.root == s.previous.root
        ) {
            s.previousWeight += weight;
            return true;
        }
        return false;
    }

    /// Process completed epoch e before counting votes in e + 1. Supply
    /// Checkpoint[e-1] and Checkpoint[e] and the roster at the first slot
    /// of each corresponding epoch. Read a missing checkpoint as zero.
    /// The result is a deep copy. Apply retain separately for realized steps.
    function step(
        State memory s,
        uint64 e,
        bytes32 previousRoot,
        bytes32 currentRoot,
        Weights memory previousDay,
        Weights memory currentDay
    ) internal pure returns (State memory n) {
        n = copy(s);
        if (e >= 2) {
            n.previous = copyPoint(s.current);
            n.bits = (s.bits << 1) & 15;
            if (justified(s.previousWeight, previousDay)) {
                n.current = Point(e - 1, previousRoot);
                n.bits |= 2;
            }
            if (justified(s.currentWeight, currentDay)) {
                n.current = Point(e, currentRoot);
                n.bits |= 1;
            }
            // Use the old checkpoints with the shifted bits. The last match wins.
            if ((n.bits & 14) == 14 && uint256(s.previous.epoch) + 3 == e) n.finalized = copyPoint(s.previous);
            if ((n.bits & 6) == 6 && uint256(s.previous.epoch) + 2 == e) n.finalized = copyPoint(s.previous);
            if ((n.bits & 7) == 7 && uint256(s.current.epoch) + 2 == e) n.finalized = copyPoint(s.current);
            if ((n.bits & 3) == 3 && uint256(s.current.epoch) + 1 == e) n.finalized = copyPoint(s.current);
        }
        n.previousWeight = s.currentWeight;
        n.currentWeight = 0;
    }

    /// Use the effective proposer window (zero before rule version 3).
    function retentionFloor(uint64 enteringEpoch, uint16 inclusionEpochs, uint16 proposerWindow)
        internal
        pure
        returns (uint64)
    {
        uint64 keep = proposerWindow == 0
            ? (inclusionEpochs > 1 ? inclusionEpochs - 1 : 1)
            : uint64(inclusionEpochs) + proposerWindow + 1;
        return enteringEpoch > keep ? enteringEpoch - keep : 0;
    }

    /// Mutates s. The caller prunes Checkpoint and Participation below the
    /// new floor. A later window increase cannot restore pruned records.
    function retain(State memory s, uint64 floor) internal pure {
        if (s.oldestEpoch < floor) s.oldestEpoch = floor;
    }

    /// Both ranges have exclusive ends. First write the authenticated parent
    /// root for every retained epoch start in [parentSlot, slot). Use the
    /// retention floor at slot. Then for each start c in (parentSlot, slot]
    /// run step(c - 1) and retain with c's own rules, even across empty epochs.
    function slotEpochs(uint64 parentSlot, uint64 slot, uint64 floor) internal pure returns (Ranges memory r) {
        if (slot <= parentSlot) revert InvalidSlot();
        r.firstWritten = parentSlot / 8 + (parentSlot % 8 == 0 ? 0 : 1);
        r.endWritten = slot / 8 + (slot % 8 == 0 ? 0 : 1);
        if (floor > r.firstWritten) r.firstWritten = floor < r.endWritten ? floor : r.endWritten;
        r.firstProcessed = parentSlot / 8 + 1;
        r.endProcessed = slot / 8 + 1;
    }
}
