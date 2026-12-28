// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../src/StateV2.sol";
import {NativeFfg as Ffg} from "../../test/r19/native/NativeFfg.sol";
import {NativeHistory} from "../../test/r19/state/NativeHistory.sol";
import {IStateBridge, FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {TrialHistory} from "../../test/r19/shs/TrialHistory.sol";
import {BlsWindow} from "../../test/r19/shs/BlsWindow.sol";
import {SeatsDuties} from "../seats_roles/SeatsDuties.sol";
import {SeatsCodec as Codec} from "./SeatsCodec.sol";
import {SeatsOpenings} from "./SeatsOpenings.sol";

/// Local registered trial 04 only. Signed T312 realizes final E296. The
/// verifier checks every included T vote and the next native step at H320.
/// It relies on sufficient honest T voters validating the projected branch.
/// It does not execute the intervening transactions or finalize T or H.
contract SeatsLink is IStateBridge {
    error BadStart();
    error BadSequence();
    error BadProof();
    error BadVote();
    error BadFinality();

    struct Link {
        Wire.Prior selected;
        Wire.Prior parent;
        bytes32 middle;
        // A264 and cutover parent 287 in E, E and 304 in P311.
        bytes[4] paths;
        bytes[] proofs;
        bytes32[] peaks;
        Codec.Frame[] suffix;
    }

    struct Work {
        FinalizedState selected;
        Ffg.State ffg;
        Ffg.Weights totals;
        TrialHistory.Frontier history;
        bytes32 head;
        bytes32 target;
        bytes32 mix;
        bytes32 seed;
        bytes32 nextSeed;
        uint64 seen;
        uint64 support;
    }

    event Endorsed(bytes32 indexed selected, bytes32 indexed target, uint64 support, uint64 endorsing);
    event Staged(bytes32 indexed head, uint64 height, bytes32 indexed selected, bytes32 indexed target);

    SeatsDuties public immutable duties;
    BlsWindow public immutable prefix;
    SeatsOpenings public immutable openings;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    bytes32 public immutable roster;
    bytes32 public immutable schedule;
    bytes32 public immutable manifest;
    FinalizedState private accepted;

    // Intermediate work is scoped to the exact reconstructed signed head.
    // Independent branches cannot overwrite one another. No caller can
    // supply a continuation state, set an accepted root or reserve a branch.
    mapping(bytes32 head => Work) private staged;

    constructor(SeatsDuties d, bytes32 pin, Wire.Prior memory initial) {
        BlsWindow window = d.prefix();
        bytes32 expected = keccak256(
            abi.encode(
                keccak256("6529.SeatsLink.v1"),
                window.plan(),
                d.manifest(),
                address(window).codehash,
                address(d).codehash
            )
        );
        (bytes32 anchor, uint64 epoch, uint64 slot, uint64 height, uint32 rule,) = window.latest();
        if (
            block.chainid != 31337 || expected != pin || window.height() != 287 || window.slot() != 287 || epoch != 33
                || slot != 264 || height != 264 || rule != 1 || window.ids(20747).length != 64 || window.grantPin() != 0
                || window.configPin() != 0x57cf16ecdddd0e3d048a7155f4004bf12f73f4d7036e68b54ddca6292b64c7bf
                || window.authorized(20747) != d.roster() || Wire.blockRoot(initial.state, initial.fieldsHash) != anchor
                || initial.state.networkId != d.network() || initial.state.height != 264 || initial.state.epoch != 33
        ) revert BadStart();
        duties = d;
        prefix = window;
        openings = new SeatsOpenings();
        bootstrap = pin;
        network = d.network();
        roster = d.roster();
        schedule = window.schedule(1);
        manifest = d.manifest();
        accepted = _record(initial.state, anchor);
    }

    function latest() external view returns (FinalizedState memory) {
        return accepted;
    }

    function _record(StateFields memory f, bytes32 root) private pure returns (FinalizedState memory) {
        return FinalizedState(
            f.networkId,
            root,
            StateV2.hash(f),
            f.epoch,
            f.height,
            f.height,
            f.nativeTime,
            f.ruleVersion,
            f.ruleScheduleRoot,
            f.rosterRoot,
            f.txHistoryAcc,
            6
        );
    }

    function _fields(StateFields calldata f, uint64 slot) private view {
        if (
            f.height != slot || f.epoch != slot / 8 || f.networkId != network
                || f.nativeTime != 20746 * 86400000 + slot * 300000 || f.ruleVersion != 2
                || f.ruleScheduleRoot != schedule || f.rosterRoot != roster || f.nextRosterHeight != 0
                || f.nextRosterRoot != 0
        ) revert BadSequence();
    }

    function _point(Wire.Prior calldata row, uint64 slot) private view returns (FinalizedState memory) {
        _fields(row.state, slot);
        if (row.fieldsHash == 0) revert BadProof();
        return _record(row.state, Wire.blockRoot(row.state, row.fieldsHash));
    }

    function _ancestor(
        bytes32 root,
        uint64 height,
        FinalizedState memory end,
        StateFields calldata fields,
        bytes calldata path
    ) private view {
        FinalizedState memory ancestor;
        ancestor.network = network;
        ancestor.blockRoot = root;
        ancestor.height = height;
        if (root == 0 || !NativeHistory.verify(ancestor, end, fields, path)) revert BadProof();
    }

    function _lastCommittee(bytes32 seed) private view returns (uint64 mask) {
        uint32[] memory indices = prefix.committeeAt(311, seed);
        if (indices.length != 8) revert BadVote();
        for (uint256 i; i < 8; ++i) {
            if (indices[i] >= 64) revert BadVote();
            mask |= uint64(1) << indices[i];
        }
    }

    function _weight(uint64 bits) private view returns (uint64 sum) {
        for (uint32 i; i < 64; ++i) {
            if ((bits >> i) & 1 == 1) sum += prefix.activeWeight(20747, i);
        }
    }

    function _open(Link calldata link) private view returns (Work memory w) {
        w.selected = _point(link.selected, 296);
        FinalizedState memory p = _point(link.parent, 311);
        _ancestor(accepted.blockRoot, 264, w.selected, link.selected.state, link.paths[0]);
        _ancestor(prefix.head(), 287, w.selected, link.selected.state, link.paths[1]);
        _ancestor(w.selected.blockRoot, 296, p, link.parent.state, link.paths[2]);
        _ancestor(link.middle, 304, p, link.parent.state, link.paths[3]);
        SeatsOpenings.Parent memory opened = openings.parent(p.blockRoot, link.proofs);
        w.totals = prefix.weights(20747);
        Ffg.State memory s = opened.ffg;
        // At P, all of e37 and seven full committees of e38 have voted.
        // These signed fixture votes all have a matching source and target.
        if (
            s.current.epoch != 37 || s.current.root != w.selected.blockRoot || s.finalized.epoch >= 37
                || s.oldestEpoch != 37 || (s.bits & 1) == 0 || opened.prior != type(uint64).max
                || opened.seen != ~_lastCommittee(opened.previousSeed) || s.previousWeight != w.totals.x
                || s.currentWeight != _weight(opened.seen) || !Ffg.justified(s.previousWeight, w.totals)
        ) revert BadFinality();
        w.history = TrialHistory.open(311, link.parent.state.txHistoryAcc, link.peaks);
        w.head = p.blockRoot;
        w.ffg = s;
        w.target = link.middle;
        w.seen = opened.seen;
        w.mix = opened.mix;
        w.seed = opened.previousSeed;
        w.nextSeed = opened.seed;
    }

    function _boundary(Work memory w, uint64 slot) private pure returns (uint64 weight) {
        uint64 epoch = slot / 8 - 1;
        bytes32 earlier = slot == 312 ? w.selected.blockRoot : w.ffg.current.root;
        weight = w.ffg.currentWeight;
        if (!Ffg.justified(weight, w.totals)) revert BadFinality();
        w.ffg = Ffg.step(w.ffg, epoch, earlier, w.target, w.totals, w.totals);
        Ffg.retain(w.ffg, Ffg.retentionFloor(epoch + 1, 2, 0));
        if (
            w.ffg.finalized.epoch != epoch - 1 || w.ffg.finalized.root != earlier || w.ffg.current.epoch != epoch
                || w.ffg.current.root != w.target
        ) revert BadFinality();
    }

    function _include(Work memory w, Codec.Frame calldata f, Wire.Context memory c) private view {
        uint64 slot = f.state.height;
        if (f.voters.length != (slot == 312 ? 7 : 8) || f.votes.length != f.voters.length) revert BadVote();
        uint64 missing = ~w.seen;
        for (uint256 i; i < f.voters.length; ++i) {
            if (f.voters[i] >= 64) revert BadVote();
            uint64 bit = uint64(1) << f.voters[i];
            if (w.seen & bit != 0) revert BadVote();
            w.seen |= bit;
        }
        // The synthetic s311 absentee is the least-index assigned voter.
        if (slot == 312 && (~w.seen != (missing & (~missing + 1)))) revert BadVote();
        if (slot == 320 && w.seen != type(uint64).max) revert BadVote();
        (, uint64 weight) = duties.checkVotes(
            slot - 1, slot, f.voters, w.seed, c.parent, c.source.epoch, c.source.root, c.target, f.votes
        );
        if (!Ffg.count(w.ffg, slot / 8, (slot - 1) / 8, c.source, weight)) revert BadVote();
    }

    function _one(Work memory w, Codec.Frame calldata f) private view returns (uint64 beforeWeight) {
        uint64 slot = w.history.height + 1;
        _fields(f.state, slot);
        bool boundary = slot % 8 == 0;
        bytes32 seed = boundary ? w.nextSeed : w.seed;
        Wire.Context memory c;
        c.parent = w.head;
        c.proposerId = prefix.proposerAt(slot, seed, f.proposer);
        c.mix = duties.revealed(slot, f.proposer, f.opening, w.mix, f.randao);
        c.manifest = manifest;
        c.source = Ffg.copyPoint(w.ffg.current);
        c.target = w.target;

        // Apply the native step before adding previous-slot duties. A
        // carried vote cannot raise the just-finished epoch's support.
        if (boundary) beforeWeight = _boundary(w, slot);
        _include(w, f, c);
        bytes memory context = Wire.context(f.state, c);
        if (TrialHistory.append(w.history, c.parent, context) != f.state.txHistoryAcc) revert BadProof();
        w.head = Codec.root(f, c, context);
        duties.checkProposal(slot, seed, f.proposer, w.head, f.proposal);
        openings.realized(w.head, f.finality, w.ffg);
        if (slot == 312) {
            w.support = beforeWeight;
            w.target = w.head;
            w.seen = 0;
            w.seed = seed;
            w.nextSeed = w.mix;
        }
        w.mix = c.mix;
    }

    function _run(Work memory w, Codec.Frame[] calldata frames) private returns (bytes32) {
        if (
            block.chainid != 31337 || msg.data.length > 125000 || accepted.height != 264 || frames.length == 0
                || frames.length > 4 || w.history.height + frames.length > 320
        ) revert BadSequence();
        uint64 endorsing;
        for (uint256 i; i < frames.length; ++i) {
            endorsing = _one(w, frames[i]);
            if (staged[w.head].history.height != 0) revert BadSequence();
        }
        if (w.history.height == 320) {
            accepted = w.selected;
            emit Endorsed(w.selected.blockRoot, w.target, w.support, endorsing);
            emit Advanced(w.selected.blockRoot, 296, w.selected.stateRoot, w.selected.nativeTimeMs);
        } else {
            staged[w.head] = w;
            emit Staged(w.head, w.history.height, w.selected.blockRoot, w.target);
        }
        return w.head;
    }

    function begin(Link calldata link) external returns (bytes32) {
        if (accepted.height != 264 || msg.data.length > 125000) revert BadSequence();
        return _run(_open(link), link.suffix);
    }

    function resume(bytes32 previousHead, Codec.Frame[] calldata frames) external returns (bytes32) {
        Work memory w = staged[previousHead];
        if (w.history.height < 312 || w.head != previousHead) revert BadSequence();
        return _run(w, frames);
    }

    /// IStateBridge accepts only a terminal continuation. Failed calls
    /// revert the whole update, including any intermediate state changes.
    function advance(bytes calldata evidence) external returns (FinalizedState memory) {
        if (msg.data.length > 125000 || accepted.height != 264) revert BadSequence();
        (bool ok, bytes memory reply) = address(this).call(bytes.concat(this.resume.selector, evidence));
        if (!ok) assembly ("memory-safe") { revert(add(reply, 32), mload(reply)) }
        if (accepted.height != 296) revert BadSequence();
        return accepted;
    }
}
