    // Head metadata is assigned only after verifying the complete signed frame.
    struct Authority {
        bytes32 checkpoint;
        bytes32 realizedRoot;
        uint64 realizedSlot;
        uint64 realizedHeight;
    }

    mapping(uint32 => Authority) public authorization;
    mapping(uint64 => bytes32) public stateAt;
    mapping(bytes32 => bytes32) public finalityDigest;
    bytes32 private headState;

    // A fix can occur in a skipped slot. Use its own scheduled prefix,
    // independently of the version in the later observation header.
    function effectiveRule(uint64 atSlot) external view returns (uint32 version, bytes32 schedulePrefix) {
        if (block.chainid != 31337 || atSlot > slot) revert WrongBranch();
        version = _version(atSlot);
        schedulePrefix = schedule[version - 1];
        if (schedulePrefix == 0) revert WrongBranch();
    }

    // Ordered native finality rules 3 and 4 use this epoch's target.
    // For rules 1 and 2, the most recent supporting target is the preceding epoch.
    function _support(uint64 e, Ffg.Point memory oldCurrent, uint8 bits) private view returns (bytes32) {
        bool third = bits & 7 == 7 && uint256(oldCurrent.epoch) + 2 == e;
        bool fourth = bits & 3 == 3 && uint256(oldCurrent.epoch) + 1 == e;
        return _dayFor((third || fourth ? e : e - 1) * 8).root;
    }

    // Only publish a change realized in an actual block. The observation
    // identifies the last target electorate needed by the winning FFG rule.
    // All earlier inputs independently used their corresponding duty lists.
    function _publish(Ffg.State memory s, bytes32 votingRoster) private {
        Ffg.Point memory p = s.finalized;
        Target storage t = targets[p.epoch];
        if (votingRoster == 0 || t.root != p.root || p.root == 0) revert NoFinality();
        // A skipped boundary can reuse an already accepted physical block.
        // Keep its original observation and evidence.
        if (observation[p.root] != 0) return;
        uint32 rule = _version(t.slot);
        FinalizedState memory selected = FinalizedState(
            network, p.root, stateAt[p.epoch], p.epoch, t.slot, t.height,
            T0 + t.slot * _slotMs(), rule, schedule[rule - 1], _dayFor(t.slot).root, head, 20
        );
        finalityDigest[p.root] = keccak256(Ffg.encode(s));
        _remember(Observation(selected, slot, slot, votingRoster));
        emit Finalized(p.epoch, p.root, t.height);
        if (t.nextRoster == 0) return;
        uint32 day = _day(t.slot) + 1;
        if (t.nextRoster != announced[day]) revert MissingTransition();
        if (authorized[day] == 0) {
            if (_day(slot) != day - 1 || votingRoster != selected.rosterRoot) revert MissingTransition();
            authorization[day] = Authority(p.root, head, slot, height);
            authorized[day] = t.nextRoster;
            emit RosterAuthorized(day, t.nextRoster, p.root);
        } else if (authorized[day] != t.nextRoster) {
            revert MissingTransition();
        }
    }

    // Optional independent comparison with the 0c1a record on the exact
    // signed realization head. Never used to set or replace the archive.
    function verifyRealization(Observation calldata o, bytes calldata proof) external view returns (bool) {
        bytes32 root = o.selected.blockRoot;
        if (observation[root] == 0 || observation[root] != keccak256(abi.encode(o))) revert NoFinality();
        bytes calldata value = StateProof.verify(o.selected.continuation, hex"0c1a", proof);
        if (value.length == 0 || finalityDigest[root] != keccak256(value)) revert NoFinality();
        return true;
    }
