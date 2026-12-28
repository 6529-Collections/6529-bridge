// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../src/StateV2.sol";
import {NativeFfg as Ffg} from "../../test/r19/native/NativeFfg.sol";
import {NativeHistory} from "../../test/r19/state/NativeHistory.sol";
import {IStateBridge, FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {TrialHistory} from "../../test/r19/shs/TrialHistory.sol";
import {BlsWindow} from "../../test/r19/shs/BlsWindow.sol";
import {ThousandDuties} from "../thousand_roles/ThousandDuties.sol";
import {ThousandCodec as Codec} from "./ThousandCodec.sol";
import {ThousandOpenings} from "./ThousandOpenings.sol";

/// Local registered trial 05 only. Signed T312 realizes final E296. The
/// verifier checks every included T vote and the next native step at H320.
/// It relies on sufficient honest T voters validating the projected branch.
/// It does not execute the intervening transactions or finalize T or H.
contract ThousandLink is IStateBridge {
    error BadStart();
    error BadSequence();
    error BadProof();
    error BadVote();
    error BadFinality();

    struct Meta {
        Wire.Prior selected;
        Wire.Prior parent;
        bytes32 middle;
        // A264 and cutover parent 287 in E, E and 304 in P311.
        bytes[4] paths;
        bytes[] proofs;
        bytes32[] peaks;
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
        bytes seen;
        uint64 support;
    }

    // The provisional post-state cannot authorize a successor until
    // all committed signatures have been verified under its own parent.
    struct Batch {
        bytes32 parent;
        bytes32 commitment;
        uint64 expected;
        uint64 checkedWeight;
        uint64 endorsing;
        uint32 count;
        uint32 verified;
    }

    mapping(bytes32 head => Batch) private batches;

    event Verified(bytes32 indexed head, uint32 start, uint32 end, uint64 weight);
    event Endorsed(bytes32 indexed selected, bytes32 indexed target, uint64 support, uint64 endorsing);
    event Staged(bytes32 indexed head, uint64 height, bytes32 indexed selected, bytes32 indexed target);

    ThousandDuties public immutable duties;
    BlsWindow public immutable prefix;
    ThousandOpenings public immutable openings;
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

    constructor(ThousandDuties d, bytes32 pin, Wire.Prior memory initial) {
        BlsWindow window = d.prefix();
        bytes32 expected = keccak256(
            abi.encode(
                keccak256("6529.ThousandLink.v1"),
                window.plan(),
                d.manifest(),
                address(window).codehash,
                address(d).codehash
            )
        );
        (bytes32 anchor, uint64 epoch, uint64 slot, uint64 height, uint32 rule,) = window.latest();
        if (
            block.chainid != 31337 || expected != pin || window.height() != 287 || window.slot() != 287 || epoch != 33
                || slot != 264 || height != 264 || rule != 1 || window.ids(20747).length != 1000
                || window.grantPin() != 0 || window.configPin() != d.configPin() || d.authority() != anchor
                || d.manifest() == 0 || d.opened() != 10 || window.authorized(20747) != d.roster()
                || Wire.blockRoot(initial.state, initial.fieldsHash) != anchor || initial.state.networkId != d.network()
                || initial.state.height != 264 || initial.state.epoch != 33
        ) revert BadStart();
        duties = d;
        prefix = window;
        openings = new ThousandOpenings();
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
            8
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

    function _open(Meta calldata link) private view returns (Work memory w) {
        w.selected = _point(link.selected, 296);
        FinalizedState memory p = _point(link.parent, 311);
        _ancestor(accepted.blockRoot, 264, w.selected, link.selected.state, link.paths[0]);
        _ancestor(prefix.head(), 287, w.selected, link.selected.state, link.paths[1]);
        _ancestor(w.selected.blockRoot, 296, p, link.parent.state, link.paths[2]);
        _ancestor(link.middle, 304, p, link.parent.state, link.paths[3]);
        ThousandOpenings.Parent memory opened = openings.parent(prefix, p.blockRoot, link.proofs);
        w.totals = prefix.weights(20747);
        Ffg.State memory s = opened.ffg;
        // At P, all of e37 and seven full committees of e38 have voted.
        // These signed fixture votes all have a matching source and target.
        if (
            s.current.epoch != 37 || s.current.root != w.selected.blockRoot || s.finalized.epoch >= 37
                || s.oldestEpoch != 37 || (s.bits & 1) == 0 || w.totals.x != w.totals.w || w.totals.f != 0
                || s.previousWeight != w.totals.x || !Ffg.justified(s.previousWeight, w.totals)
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

    modifier live() {
        if (accepted.height != 264 || block.chainid != 31337 || msg.data.length > 125000) revert BadSequence();
        _;
    }

    /// A complete head is available for continuation. Only latest() is final.
    function progress(bytes32 head) external view returns (uint64 height, uint32 verified, bool complete) {
        height = staged[head].history.height;
        Batch storage b = batches[head];
        verified = b.verified;
        complete = height != 0 && verified == b.count;
    }

    function begin(Meta calldata link) external live returns (bytes32) {
        Work memory w = _open(link);
        if (staged[w.head].history.height != 0 || w.head == 0) revert BadSequence();
        staged[w.head] = w;
        emit Staged(w.head, 311, w.selected.blockRoot, w.target);
        return w.head;
    }

    /// Reconstruct and authenticate the header and the expected weight.
    /// This is only a provisional calculation until votes() completes.
    function openFrame(bytes32 parent, Codec.Frame calldata f) external live returns (bytes32) {
        Work memory w = staged[parent];
        if (
            w.history.height < 311 || w.history.height >= 320 || w.head != parent
                || batches[parent].verified != batches[parent].count
        ) revert BadSequence();
        uint64 slot = w.history.height + 1;
        _fields(f.state, slot);
        bool boundary = slot % 8 == 0;
        bytes32 seed = boundary ? w.nextSeed : w.seed;
        Wire.Context memory c;
        c.parent = parent;
        c.proposerId = prefix.proposerAt(slot, seed, f.proposer);
        c.mix = duties.revealed(slot, f.proposer, f.opening, w.mix, f.randao);
        c.manifest = manifest;
        c.source = Ffg.copyPoint(w.ffg.current);
        c.target = w.target;

        // Native step before inclusion. The votes for s311 and s319 are
        // carried across their respective boundaries under the old source.
        uint64 beforeWeight;
        if (boundary) beforeWeight = _boundary(w, slot);
        uint64 expected;
        (w.head, expected, w.seen) = openings.project(prefix, f, c, w.seen);
        if (w.head == 0 || staged[w.head].history.height != 0) revert BadSequence();
        if (!Ffg.count(w.ffg, slot / 8, (slot - 1) / 8, c.source, expected)) revert BadVote();
        if (TrialHistory.append(w.history, parent, Wire.context(f.state, c)) != f.state.txHistoryAcc) {
            revert BadProof();
        }
        duties.checkProposal(slot, seed, f.proposer, w.head, f.proposal);
        openings.realized(w.head, f.finality, w.ffg);
        if (slot == 312) {
            w.support = beforeWeight;
            w.target = w.head;
            w.seed = seed;
            w.nextSeed = w.mix;
        }
        w.mix = c.mix;
        staged[w.head] = w;
        Batch storage b = batches[w.head];
        b.parent = parent;
        b.commitment = keccak256(abi.encode(f.voters, f.hashes));
        b.expected = expected;
        b.endorsing = beforeWeight;
        b.count = uint32(f.voters.length);
        emit Staged(w.head, slot, w.selected.blockRoot, w.target);
        return w.head;
    }

    function _verify(bytes32 parent, uint32[] calldata indices, bytes[] calldata signatures)
        private
        view
        returns (uint64 weight)
    {
        Work storage previous = staged[parent];
        uint64 duty = previous.history.height;
        Ffg.Point storage source = previous.ffg.current;
        (, weight) = duties.checkVotes(
            duty, duty + 1, indices, previous.seed, parent, source.epoch, source.root, previous.target, signatures
        );
    }

    /// A replacement relay can read progress(head) and submit the next
    /// contiguous slice. Hashes are in the authenticated SHV2 body order.
    /// Each preimage is rechecked under the registered key, duty and leaf.
    function votes(
        bytes32 head,
        uint32 start,
        uint32[] calldata voters,
        bytes32[] calldata hashes,
        bytes[] calldata signatures
    ) external live returns (uint32 end) {
        Batch storage b = batches[head];
        if (
            b.count == 0 || b.verified != start || signatures.length == 0 || signatures.length > 48
                || start + signatures.length > b.count || voters.length != b.count || hashes.length != b.count
                || keccak256(abi.encode(voters, hashes)) != b.commitment
        ) revert BadSequence();
        for (uint256 i; i < signatures.length; ++i) {
            if (keccak256(signatures[i]) != hashes[start + i]) revert BadVote();
        }
        end = start + uint32(signatures.length);
        b.checkedWeight += _verify(b.parent, voters[start:end], signatures);
        b.verified = end;
        emit Verified(head, start, end, b.checkedWeight);
        if (end == b.count) {
            if (b.checkedWeight != b.expected) revert BadVote();
            Work storage w = staged[head];
            if (w.history.height == 320) {
                accepted = w.selected;
                emit Endorsed(accepted.blockRoot, w.target, w.support, b.endorsing);
                emit Advanced(accepted.blockRoot, 296, accepted.stateRoot, accepted.nativeTimeMs);
            }
        }
    }

    /// The application can submit the last slice atomically with its
    /// claim. Earlier or incomplete slices revert through this interface.
    function advance(bytes calldata evidence) external live returns (FinalizedState memory) {
        (bool ok, bytes memory reply) = address(this).call(bytes.concat(this.votes.selector, evidence));
        if (!ok) assembly ("memory-safe") { revert(add(reply, 32), mload(reply)) }
        if (accepted.height != 296) revert BadSequence();
        return accepted;
    }
}
