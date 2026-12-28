    struct Input {
        FinalizedState old;
        FinalizedState selected;
        StateFields fields;
        StateFields parent;
        bytes32 root;
        bytes32 terminal;
        uint64[6] eligible;
        Ffg.Weights totals;
    }

    function _available(uint32 mask, uint8 size, uint64[6] calldata eligible)
        private pure returns (uint64 credit)
    {
        if (size != 1 || mask >> 6 != 0) revert BadOpening();
        for (uint256 i; i < 6; ++i) {
            if (((mask >> i) & 1) == 1) credit += eligible[i];
        }
    }

    // P is the exact parent of the first signed target. Under the same
    // authenticated TxHistory root, bind selected E and both retained
    // checkpoint roots. A retained checkpoint is not itself finality.
    function _path(Input calldata a, bytes32 previous, bytes32 target, bytes[] calldata proofs)
        private pure
    {
        StateFields calldata p = a.parent;
        FinalizedState memory end;
        end.network = p.networkId;
        end.blockRoot = a.root;
        end.stateRoot = StateV2.hash(p);
        end.height = p.height;
        end.nativeTimeMs = p.nativeTime;
        end.epoch = p.epoch;
        end.rule = p.ruleVersion;
        end.rosterRoot = p.rosterRoot;
        end.scheduleRoot = p.ruleScheduleRoot;
        if (a.selected.height != 312 || a.selected.slot != 312 || p.height != 335 || p.epoch != 41
            || !NativeHistory.verify(a.selected, end, p, proofs[10])) revert BadOpening();
        FinalizedState memory atHeight;
        atHeight.network = p.networkId;
        atHeight.height = 320;
        atHeight.blockRoot = previous;
        if (!NativeHistory.verify(atHeight, end, p, proofs[11])) revert BadOpening();
        atHeight.height = 328;
        atHeight.blockRoot = target;
        if (!NativeHistory.verify(atHeight, end, p, proofs[12])) revert BadOpening();
        if (a.old.slot == 304 && (a.old.continuation != previous || a.terminal != target)) revert BadOpening();
    }

    function base(Input calldata a, bytes calldata ancestry, bytes[] calldata proofs)
        external pure returns (Base memory info)
    {
        FinalizedState calldata e = a.selected;
        bool delayed = e.slot == 312;
        uint64 epoch = a.parent.epoch + 1;
        if (epoch < 4 || proofs.length != (delayed ? 13 : epoch == 40 ? 12 : 9)) revert BadOpening();
        if (!NativeHistory.verify(a.old, e, a.fields, ancestry)) revert BadOpening();
        bytes32 root = a.root;
        Ffg.State memory s = _ffg(root, proofs[0]);
        if (s.current.epoch != e.epoch || s.current.root != e.blockRoot || s.finalized.epoch >= e.epoch) {
            revert BadOpening();
        }
        bytes32 previous = _get32(root, 0x0c18, epoch - 2, proofs[1]);
        info.target = _get32(root, 0x0c18, epoch - 1, proofs[2]);
        (info.seen, info.seenSize) = _seen(root, epoch - 1, proofs[3]);
        if (s.currentWeight > _available(info.seen, info.seenSize, a.eligible)
            || s.previousWeight > a.totals.x || !Ffg.justified(s.currentWeight, a.totals)
            || !Ffg.justified(s.previousWeight, a.totals)) revert BadOpening();
        if (delayed) {
            // This one branch has retained epochs 40 and 41. Both old
            // justified fields still point to E39. The first inclusion of
            // duty 327 entered previousWeight after the step into epoch 41.
            if (s.previous.epoch != e.epoch || s.previous.root != e.blockRoot || s.bits != 14
                || s.oldestEpoch != 40 || s.finalized.epoch != 38) revert BadOpening();
            if (a.old.slot == 304 && s.finalized.root != a.old.blockRoot) revert BadOpening();
            (uint32 mask, uint8 size) = _seen(root, 40, proofs[9]);
            if (s.previousWeight > _available(mask, size, a.eligible)) revert BadOpening();
            _path(a, previous, info.target, proofs);
        } else if ((s.bits & 1) == 0 || previous != e.blockRoot) revert BadOpening();

        info.previousSeed = _get32(root, 0x0c11, epoch - 3, proofs[4]);
        info.seed = _get32(root, 0x0c11, epoch - 2, proofs[5]);
        info.nextSeed = _get32(root, 0x0c11, epoch - 1, proofs[6]);
        info.mix = info.nextSeed;
        // Run all native rules in order before processing T's own body.
        info.ffg = Ffg.step(s, epoch - 1, previous, info.target, a.totals, a.totals);
        Ffg.retain(info.ffg, Ffg.retentionFloor(epoch, 2, 0));
        if (info.ffg.finalized.epoch != e.epoch || info.ffg.finalized.root != e.blockRoot
            || info.ffg.current.epoch != epoch - 1 || info.ffg.current.root != info.target) revert BadOpening();
    }
