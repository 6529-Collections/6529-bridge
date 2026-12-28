// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";
import {CompactLink} from "./CompactLink.sol";
import {ClockLink, ClockOpenings} from "./ClockLink.sol";
import {LinkProofs} from "./LinkProofs.sol";
import {FinalizedState} from "../state/IStateBridge.sol";

/// Local outage recovery. Check each required daily change with exactly
/// the ordinary verifier. Keep the published checkpoint unchanged until
/// someone proves the requested endpoint from the verified predecessor.
abstract contract Resumable is CompactLink {
    struct Step {
        bytes32 scope;
        bytes32 roster;
        FinalizedState prior;
    }

    event Prepared(bytes32 indexed scope, uint32 indexed day, bytes32 indexed prior, bytes32 roster);
    mapping(uint32 => Step) private steps;
    uint32 public publishedThrough;

    constructor() {
        uint32 day = _day(accepted.slot);
        publishedThrough = authorized[day + 1] == 0 ? day : day + 1;
    }

    /// Every accepted state change invalidates all outstanding paths.
    function scope() public view returns (bytes32) {
        return keccak256(abi.encode(block.chainid, address(this), bootstrap, accepted));
    }

    /// Storage caching only. A cached list does not authorize an update.
    function installed(uint32 day) external view returns (bytes32) {
        return rosters[day].root;
    }

    /// The returned height identifies the exact old checkpoint to open
    /// in a native ancestry witness. A zero root means the step is absent.
    function progress(uint32 day) external view returns (uint64 height, bytes32 root, bytes32 roster) {
        Step storage step = steps[day];
        if (step.scope == 0 || step.scope != scope()) return (0, 0, 0);
        return (step.prior.height, step.prior.blockRoot, step.roster);
    }

    function _prior(bytes32 tag, uint32 day) private returns (FinalizedState memory) {
        if (day <= publishedThrough) return accepted;
        Step storage step = steps[day];
        if (step.scope == 0 || step.scope != tag) revert BadSequence();
        // Activate this step's independently checked list only for this
        // verification. Nothing from an unrelated scope can select a roster.
        authorized[day] = step.roster;
        return step.prior;
    }

    /// No caller owns or reserves a route. Anyone can prove the next
    /// handover, resume a shorter valid path, or publish directly.
    function prepare(bytes32 tag, Link[] calldata links) external {
        if (block.chainid != _destination() || tag == 0 || tag != scope() || links.length != 1) revert BadSequence();
        Link calldata link = links[0];
        uint32 day = _day(link.selected.state.epoch * 8);
        uint32 next = day + 1;
        if (
            next <= publishedThrough || next > 20763 || steps[next].scope == tag
                || link.selected.state.nextRosterRoot == 0
        ) revert BadSequence();
        FinalizedState memory e = _link(_prior(tag, day), link);
        bytes32 root = authorized[next];
        if (root == 0 || root != link.selected.state.nextRosterRoot) revert BadRoster();
        steps[next] = Step(tag, root, e);
        delete authorized[next];
        if (day > publishedThrough) delete authorized[day];
        emit Prepared(tag, next, e.blockRoot, root);
    }

    /// Evidence consists of the current 32-byte scope followed by the
    /// ordinary ABI encoding of a single Link[] element.
    function advance(bytes calldata evidence) public virtual override returns (FinalizedState memory) {
        if (evidence.length < 32 || bytes32(evidence[:32]) != scope()) revert BadSequence();
        return super.advance(evidence[32:]);
    }

    function verify(Link[] calldata links) public virtual override returns (FinalizedState memory e) {
        if (block.chainid != _destination() || msg.sender != address(this) || links.length != 1) revert BadSequence();
        Link calldata link = links[0];
        uint32 day = _day(link.selected.state.epoch * 8);
        bytes32 tag = scope();
        e = _link(_prior(tag, day), link);
        for (uint32 d = publishedThrough + 1; d < day; ++d) {
            if (steps[d].scope != tag) revert BadSequence();
            authorized[d] = steps[d].roster;
        }
        accepted = e;
        publishedThrough = link.selected.state.nextRosterRoot == 0 ? day : day + 1;
        emit Advanced(e.blockRoot, e.height, e.stateRoot, e.nativeTimeMs);
    }
}

contract RecoveryLink is Resumable {
    constructor(bytes32 expected, Start memory start, Point memory initial, LinkProofs helper)
        CompactLink(expected, start, initial, helper)
    {}
}

contract RecoveryClock is ClockLink, Resumable {
    constructor(bytes32 expected, Start memory start, Point memory initial, ClockOpenings helper)
        ClockLink(expected, start, initial, helper)
    {}

    // Use the 30-second calendar and ordinary compact checks unchanged.
    function _slotMs() internal pure override(CompactLink, ClockLink) returns (uint64) {
        return ClockLink._slotMs();
    }

    function _day(uint64 slot) internal pure override(CompactLink, ClockLink) returns (uint32) {
        return ClockLink._day(slot);
    }

    function _fields(StateFields memory s, uint64 slot) internal view override(CompactLink, ClockLink) {
        ClockLink._fields(s, slot);
    }

    function advance(bytes calldata evidence) public override(CompactLink, Resumable) returns (FinalizedState memory) {
        return Resumable.advance(evidence);
    }

    function verify(Link[] calldata links) public override(CompactLink, Resumable) returns (FinalizedState memory) {
        return Resumable.verify(links);
    }
}
