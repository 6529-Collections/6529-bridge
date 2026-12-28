// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ShsOpenings} from "./ShsOpenings.sol";

import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {RotationDuties} from "./RotationDuties.sol";
import {ShsLink as Short} from "./ShsLink.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";
import {TrialHistory} from "./TrialHistory.sol";

/// The short rotation fixture uses six seats followed by five. Its first
/// complete four-epoch proposer history for Rule 3 spans both lists.
contract RotationOpenings is ShsOpenings {
    error BadProof();
    error BadFinality();
    error BadVote();

    uint32 private constant FIRST = 20747;
    uint32 private constant SECOND = 20748;

    /// Finish the old epoch before crediting any late inclusion. Both
    /// epochs in each supported boundary step use one and the same list.
    function _step(Short.Work memory w, Ffg.Point memory earlier) private pure returns (uint64 support) {
        uint64 e = earlier.epoch + 1;
        support = w.ffg.currentWeight;
        if (!Ffg.justified(support, w.totals)) revert BadFinality();
        w.ffg = Ffg.step(w.ffg, e, earlier.root, w.target, w.totals, w.totals);
        Ffg.retain(w.ffg, Ffg.retentionFloor(e + 1, 2, e + 1 < 72 ? 0 : 4));
        if (
            w.ffg.finalized.epoch != earlier.epoch || w.ffg.finalized.root != earlier.root || w.ffg.current.epoch != e
                || w.ffg.current.root != w.target
        ) revert BadFinality();
    }

    function _include(RotationDuties duties, Short.Work memory w, Wire.Frame calldata f, Wire.Context memory c)
        private
        view
    {
        if (f.voter >= 6) revert BadVote();
        uint32 bit = uint32(1) << f.voter;
        if (w.seen & bit != 0) revert BadVote();
        uint64 slot = f.state.height;
        (, uint64 weight) =
            duties.checkVote(slot - 1, slot, f.voter, w.seed, c.parent, c.source.epoch, c.source.root, c.target, f.vote);
        if (!Ffg.count(w.ffg, slot / 8, (slot - 1) / 8, c.source, weight)) revert BadVote();
        w.seen |= bit;
    }

    function step(
        RotationDuties duties,
        Short.Work memory w,
        Wire.Frame calldata f,
        Ffg.Point calldata earlier,
        uint32 mask
    ) external view returns (Short.Work memory, uint64 beforeWeight) {
        uint64 slot = f.state.height;
        bool boundary = slot % 8 == 0;
        bytes32 seed = boundary ? w.nextSeed : w.seed;
        Wire.Context memory c;
        c.parent = w.head;
        c.source = Ffg.copyPoint(w.ffg.current);
        c.target = w.target;
        c.manifest = duties.manifest(slot < 576 ? FIRST : SECOND);
        if (boundary) beforeWeight = _step(w, earlier);
        c.proposerId = duties.lists()
            .proposerAt(f.state.rosterRoot, duties.network(), slot, seed, f.proposer, slot == 616 ? mask : 0);
        c.mix = duties.revealed(slot, f.proposer, f.opening, w.mix, f.randao);
        if (f.vote.length != 0) _include(duties, w, f, c);
        bytes memory context = Wire.contextAt(f.state, c);
        if (TrialHistory.appendAt(w.history, c.parent, context) != f.state.txHistoryAcc) revert BadProof();
        bytes32 voteRoster = slot == 576 ? duties.roster(FIRST) : f.state.rosterRoot;
        w.head = Wire.rootAt(f, c, context, voteRoster);
        duties.checkProposal(slot, f.proposer, w.head, f.proposal);
        this.realized(w.head, f.finality, w.ffg);
        if (boundary) {
            w.target = w.head;
            w.seen = 0;
            w.seed = seed;
            w.nextSeed = w.mix;
        }
        w.mix = c.mix;
        return (w, beforeWeight);
    }

    function rotationBase(bytes32 root, uint64 e, bytes[] calldata proofs)
        external
        pure
        returns (Base memory info, uint32[4] memory history)
    {
        if (root == 0 || (e != 69 && e != 73 && e != 74) || proofs.length != (e == 74 ? 10 : 6)) {
            revert BadOpening();
        }
        info.ffg = _ffg(root, proofs[0]);
        info.prior = _participants(root, e, proofs[1]);
        info.seen = _participants(root, e + 1, proofs[2]);
        info.previousSeed = _mix(root, e - 1, proofs[3]);
        info.seed = _mix(root, e, proofs[4]);
        info.mix = _mix(root, e + 1, proofs[5]);
        if (e >= 72 && (info.prior >= 32 || info.seen >= 32)) revert BadOpening();
        if (e == 74) {
            for (uint64 i; i < 4; ++i) {
                history[i] = _participants(root, 70 + i, proofs[6 + i]);
                if (i >= 2 && history[i] >= 32) revert BadOpening();
            }
        }
    }
}
