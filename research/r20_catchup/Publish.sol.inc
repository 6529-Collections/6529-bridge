    // The roster verifier can progress across days without publishing to apps.
    function latest() external view returns (FinalizedState memory) {
        return published;
    }

    function frontier() external view returns (FinalizedState memory) {
        return accepted;
    }

    // PairPermit must check that the exact old authority finished in time.
    // This digest is distinct from the application's observation mapping.
    function frontierReceipt(bytes32 root) external view returns (bytes32) {
        FinalizedState memory s = accepted;
        if (root != s.blockRoot || s.height == 0 || supportedSlot != s.slot + 23) return 0;
        return keccak256(abi.encode(Observation(s, s.slot + 16, supportedSlot, s.rosterRoot)));
    }

    event Handover(uint32 indexed day, bytes32 indexed root, bytes32 indexed next);

    function _finish(bytes calldata evidence)
        private
        returns (FinalizedState memory e, bytes32 next, StateFields memory state)
    {
        bytes memory result = this.verify(evidence);
        if (result.length == 0) revert BadSequence();
        (e, next, state) = abi.decode(result, (FinalizedState, bytes32, StateFields));
        _authorize(e, next);
        accepted = e;
    }

    function handover(bytes calldata evidence) external {
        (FinalizedState memory e, bytes32 next,) = _finish(evidence);
        if (
            next == 0 || e.slot % _slotsPerDay() != _fixSlot()
                || supportedSlot != e.slot + 23 || e.slot + 24 != _slotsPerDay() * uint64(_day(e.slot) + 1 - _day(0))
        ) revert BadSequence();
        emit Handover(_day(e.slot) + 1, e.blockRoot, next);
    }

    function _publish(FinalizedState memory e) private {
        if (e.height <= published.height || e.slot + 23 != supportedSlot) revert BadSequence();
        _remember(Observation(e, e.slot + 16, supportedSlot, e.rosterRoot));
        published = e;
        emit Advanced(e.blockRoot, e.height, e.stateRoot, e.nativeTimeMs);
    }

    // Ordinary single-link publication already checks ancestry from the public head.
    function advance(bytes calldata evidence) public virtual returns (FinalizedState memory e) {
        if (accepted.blockRoot != published.blockRoot) revert BadSequence();
        (e,,) = _finish(evidence);
        _publish(e);
    }

    // A public A -> E history path is required in addition to the roster handover links.
    function catchUp(bytes calldata evidence, bytes calldata ancestry) external returns (FinalizedState memory e) {
        if (accepted.blockRoot == published.blockRoot) revert BadSequence();
        StateFields memory state;
        (e,, state) = _finish(evidence);
        if (!NativeHistory.verify(published, e, state, ancestry)) revert BadLink();
        _publish(e);
    }

    // Other relays can publish the last fully verified fix if no later proof is ready.
    function publishFix(StateFields calldata state, bytes calldata ancestry) external returns (FinalizedState memory e) {
        e = accepted;
        if (published.blockRoot == e.blockRoot || e.slot % _slotsPerDay() != _fixSlot()) revert BadSequence();
        if (!NativeHistory.verify(published, e, state, ancestry)) revert BadLink();
        _publish(e);
    }
