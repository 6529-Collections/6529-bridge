    // A late inclusion carries evidence of a vote for the earlier, executed T.
    // It cannot affect the completed step or retroactively authorize a roster.
    event LateSupport(
        bytes32 indexed target, uint64 duty, uint32 newlySeen, uint64 beforeStep, uint64 carried, uint64 afterInclusion
    );

    function _late(Work memory w, Link calldata link, R20Roster.Day storage d, FinalizedState memory e)
        private
        returns (uint64)
    {
        if (w.slot != 327 || w.epoch != 40 || _day(328) != _day(e.slot) || _version(328) != 2
            || e.rule != 2 || link.selected.state.nextRosterRoot != 0 || link.suffix[8].votePoints.length != 1) {
            revert BadSequence();
        }
        uint32 beforeMask = w.seen;
        openings.participation(w.tip, link.proofs[9], beforeMask, d.ids.length);
        Ffg.Weights memory totals = Ffg.Weights(d.w, d.x, d.f, true);
        uint64 beforeStep = w.base.ffg.currentWeight;
        if (Ffg.justified(beforeStep, totals)) revert BadLink();

        // Apply the native step on the tally in slot 327 only. No vote
        // inside the successor frame can affect this step.
        Ffg.State memory n = openings.step(w.base.ffg, 40, w.base.target, w.target, totals);
        if (n.finalized.epoch != e.epoch || n.finalized.root != e.blockRoot
            || n.current.epoch != 39 || n.current.root != w.base.target
            || n.previous.epoch != 39 || n.previous.root != w.base.target
            || n.previousWeight != beforeStep || n.currentWeight != 0) revert BadLink();
        w.base.ffg = n;
        uint64 carried = n.previousWeight;

        // The new proposer uses epoch 41's seed. Duty 327 continues to use
        // epoch 40's draw, first-inclusion mask, target and original roster.
        _signed(w, link.suffix[8], 328, d);
        uint64 afterInclusion = w.base.ffg.previousWeight;
        uint32 newlySeen = w.seen ^ beforeMask;
        if (newlySeen == 0 || (newlySeen & (newlySeen - 1)) != 0
            || w.base.ffg.currentWeight != 0 || afterInclusion <= carried
            || !Ffg.justified(afterInclusion, totals)) revert BadLink();
        openings.realized(w.tip, link.proofs[10], w.base.ffg);
        openings.participation(w.tip, link.proofs[11], w.seen, d.ids.length);
        emit LateSupport(w.target, 327, newlySeen, beforeStep, carried, afterInclusion);
        return afterInclusion;
    }
