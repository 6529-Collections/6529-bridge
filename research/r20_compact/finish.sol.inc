    uint64 public supportedSlot;

    function effectiveRule(uint64 atSlot) external view returns (uint32 version, bytes32 schedulePrefix) {
        if (block.chainid != _destination() || atSlot > supportedSlot) revert BadBlock();
        version = _version(atSlot);
        schedulePrefix = schedule[version - 1];
        if (schedulePrefix == 0) revert BadBlock();
    }

    // Evidence through the last old slot proves an endorsement of T, not
    // an epoch transition at the next slot. Never publish T as finalized.
    event Supported(uint64 indexed epoch, bytes32 indexed target, bytes32 indexed terminal,
                    uint64 throughSlot, uint64 weight, uint64 w, uint64 x, uint64 f);

    function _link(FinalizedState memory old, Link calldata link) internal returns (FinalizedState memory e) {
        e = _point(link.selected);
        uint32 day = _day(e.slot);
        if (e.epoch <= old.epoch || e.height <= old.height || e.slot <= supportedSlot
            || day != _day(e.slot + 23) || link.suffix.length < 2 || link.suffix.length > 8 || link.successor.length != 0) {
            revert BadSequence();
        }
        R20Roster.Day storage d = _list(day, link.current);
        if (d.root != e.rosterRoot) revert BadRoster();
        Work memory w = _parent(link.parent, e, d);
        if (w.slot != e.slot + 15 || w.height != e.height + 15) revert BadSequence();
        bytes32 future = link.selected.state.nextRosterRoot;
        if (link.parent.state.nextRosterRoot != future) revert BadRoster();
        for (uint256 i; i < link.suffix.length; ++i) {
            R20Evidence.Frame calldata f = link.suffix[i];
            if (f.signedBlock.length < 422 || uint64(bytes8(f.signedBlock[44:])) != e.slot + 16 + i) {
                revert BadSequence();
            }
            if (f.state.nextRosterRoot != future) revert BadRoster();
        }

        // P's proofs bind the actual E and previous target, the three mixes,
        // counted participation, and the realized FFG state before T.
        w.base = openings.base(old, e, link.selected.state, link.ancestry, w.tip, w.endorsedEpoch, link.proofs);
        _endorse(w, link, d, e);
        for (uint256 i = 1; i < link.suffix.length; ++i) _signed(w, link.suffix[i], w.slot + 1, d);
        uint64 weight = w.base.ffg.currentWeight;
        if (!Ffg.justified(weight, Ffg.Weights(d.w, d.x, d.f, true))) revert BadLink();
        // Distinguish an actual underweight prefix from an incomplete but
        // already well-supported one. Neither case can activate the roster.
        if (link.suffix.length != 8) revert BadSequence();
        openings.realized(w.tip, link.proofs[8], w.base.ffg);
        emit Supported(w.epoch, w.target, w.tip, w.slot, weight, d.w, d.x, d.f);

        // T is the checked realization header, while the last seven verified
        // frames establish support before the next epoch or roster boundary.
        supportedSlot = w.slot;
        e.continuation = w.target;
        _remember(Observation(e, w.epoch * 8, w.slot, d.root));
        _authorize(e, future);
    }
