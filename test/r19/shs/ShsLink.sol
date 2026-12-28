// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {NativeHistory} from "../state/NativeHistory.sol";
import {IStateBridge, FinalizedState} from "../state/IStateBridge.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";
import {TrialHistory} from "./TrialHistory.sol";
import {TrialDuties} from "./TrialDuties.sol";
import {BlsWindow} from "./BlsWindow.sol";
import {ShsOpenings} from "./ShsOpenings.sol";

/// @notice Direct checkpoint updates within the synthetic SHS window.
/// @dev The incoming roster and its duty plan are fixed independently of
/// the submitted target. The regular path checks T's realized E, the exact
/// included votes justifying T and the terminal state transition. This
/// uses the native assumption that sufficient honest target voters run
/// full validation. Neither a proposer nor an opening authenticates itself.
contract ShsLink is IStateBridge {
    error BadStart();
    error BadSequence();
    error BadProof();
    error BadVote();
    error BadFinality();

    struct Link {
        Wire.Prior selected;
        Wire.Prior parent;
        bytes32 middle;
        // A in E, cutover parent in E, E in P, intermediate target in P.
        bytes[4] paths;
        bytes[] proofs;
        bytes32[] peaks;
        Wire.Frame[] suffix;
    }

    struct Work {
        Ffg.State ffg;
        Ffg.Weights totals;
        TrialHistory.Frontier history;
        bytes32 head;
        bytes32 target;
        bytes32 mix;
        bytes32 seed;
        bytes32 nextSeed;
        uint32 seen;
    }

    struct Outcome {
        FinalizedState result;
        bytes32 endorsed;
        uint64 support;
        uint64 endorsing;
    }

    event Endorsed(bytes32 indexed selected, bytes32 indexed target, uint64 support, uint64 endorsing);

    TrialDuties public immutable duties;
    BlsWindow public immutable prefix;
    ShsOpenings public immutable openings;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    bytes32 public immutable roster;
    bytes32 public immutable schedule;
    bytes32 public immutable manifest;
    FinalizedState private accepted;

    constructor(TrialDuties d, bytes32 pin, Wire.Prior memory initial) {
        BlsWindow window = d.prefix();
        bytes32 expected = keccak256(abi.encode(keccak256("6529.ShsLink.v1"), window.plan(), d.manifest()));
        (bytes32 anchor, uint64 epoch, uint64 slot, uint64 height, uint32 rule,) = window.latest();
        if (
            block.chainid != 31337 || expected != pin || window.height() != 287 || window.slot() != 287 || epoch != 33
                || slot != 264 || height != 264 || rule != 1 || window.ids(20747).length != 6
                || window.authorized(20747) != d.roster() || Wire.blockRoot(initial.state, initial.fieldsHash) != anchor
        ) revert BadStart();
        duties = d;
        prefix = window;
        openings = new ShsOpenings();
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
            3
        );
    }

    function _fields(StateFields calldata f, uint64 slot) private view {
        if (
            slot < 288 || slot >= 352 || f.height != slot || f.epoch != slot / 8 || f.networkId != network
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

    function _weight(uint32 bits) private view returns (uint64 sum) {
        for (uint32 i; i < 6; ++i) {
            if ((bits >> i) & 1 == 1) sum += prefix.activeWeight(20747, i);
        }
    }

    function _open(Link calldata link, FinalizedState memory selected) private view returns (Work memory w) {
        uint64 e = selected.epoch;
        FinalizedState memory p = _point(link.parent, selected.height + 15);
        _ancestor(accepted.blockRoot, accepted.height, selected, link.selected.state, link.paths[0]);
        _ancestor(prefix.head(), 287, selected, link.selected.state, link.paths[1]);
        // The projection lacks Checkpoint records. Prove the two exact
        // epoch-start ancestors by height on its gapless signed branch.
        _ancestor(selected.blockRoot, selected.height, p, link.parent.state, link.paths[2]);
        _ancestor(link.middle, selected.height + 8, p, link.parent.state, link.paths[3]);
        ShsOpenings.Base memory opened = openings.base(p.blockRoot, e, link.proofs);
        w.totals = prefix.weights(20747);
        Ffg.State memory s = opened.ffg;
        // In this restricted trial every first inclusion counts on the
        // canonical branch. Do not infer this equality on general histories.
        if (
            s.current.epoch != e || s.current.root != selected.blockRoot || s.finalized.epoch >= e || s.oldestEpoch != e
                || (s.bits & 1) == 0 || s.previousWeight != _weight(opened.prior)
                || s.currentWeight != _weight(opened.seen) || !Ffg.justified(s.previousWeight, w.totals)
        ) revert BadFinality();
        w.history = TrialHistory.open(p.height, link.parent.state.txHistoryAcc, link.peaks);
        w.head = p.blockRoot;
        w.ffg = s;
        w.target = link.middle;
        w.seen = opened.seen;
        w.mix = opened.mix;
        w.seed = opened.previousSeed;
        w.nextSeed = opened.seed;
    }

    function _boundary(Work memory w, Ffg.Point memory finalPoint) private pure returns (uint64 weight) {
        uint64 epoch = finalPoint.epoch + 1;
        weight = w.ffg.currentWeight;
        if (!Ffg.justified(weight, w.totals)) revert BadFinality();
        w.ffg = Ffg.step(w.ffg, epoch, finalPoint.root, w.target, w.totals, w.totals);
        Ffg.retain(w.ffg, Ffg.retentionFloor(epoch + 1, 2, 0));
        if (
            w.ffg.finalized.epoch != finalPoint.epoch || w.ffg.finalized.root != finalPoint.root
                || w.ffg.current.epoch != epoch || w.ffg.current.root != w.target
        ) revert BadFinality();
    }

    function _include(Work memory w, Wire.Frame calldata f, Wire.Context memory c) private view {
        if (f.voter >= 6) revert BadVote();
        uint32 bit = uint32(1) << f.voter;
        if (w.seen & bit != 0) revert BadVote();
        uint64 slot = f.state.height;
        (, uint64 weight) =
            duties.checkVote(slot - 1, slot, f.voter, w.seed, c.parent, c.source.epoch, c.source.root, c.target, f.vote);
        if (!Ffg.count(w.ffg, slot / 8, (slot - 1) / 8, c.source, weight)) revert BadVote();
        w.seen |= bit;
    }

    function _one(Work memory w, Wire.Frame calldata f, uint64 slot, Ffg.Point memory earlier)
        private
        view
        returns (uint64 beforeWeight)
    {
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

        // A last-slot vote carried into the next epoch is authenticated
        // under its own duty. It cannot increase the just-finished tally.
        if (boundary) beforeWeight = _boundary(w, earlier);
        if (f.vote.length != 0) _include(w, f, c);
        bytes memory context = Wire.context(f.state, c);
        if (TrialHistory.append(w.history, c.parent, context) != f.state.txHistoryAcc) revert BadProof();
        w.head = Wire.root(f, c, context);
        duties.checkProposal(slot, seed, f.proposer, w.head, f.proposal);
        openings.realized(w.head, f.finality, w.ffg);
        if (boundary) {
            w.target = w.head;
            w.seen = 0;
            w.seed = seed;
            w.nextSeed = w.mix;
        }
        w.mix = c.mix;
    }

    function verify(Link calldata link) external view returns (Outcome memory out) {
        if (msg.sender != address(this) || link.suffix.length != 9) revert BadSequence();
        uint64 e = link.selected.state.epoch;
        if (e <= accepted.epoch || e < 36 || e > 38) revert BadSequence();
        out.result = _point(link.selected, e * 8);
        Work memory w = _open(link, out.result);
        uint64 targetSlot = (e + 2) * 8;
        out.support = _one(w, link.suffix[0], targetSlot, Ffg.Point(e, out.result.blockRoot));
        out.endorsed = w.head;
        Ffg.Point memory middle = Ffg.Point(e + 1, link.middle);
        for (uint64 i = 1; i <= 8; ++i) {
            out.endorsing = _one(w, link.suffix[i], targetSlot + i, middle);
        }
    }

    function advance(bytes calldata evidence) external returns (FinalizedState memory result) {
        if (block.chainid != 31337 || evidence.length > 131072) revert BadSequence();
        (bool ok, bytes memory reply) = address(this).staticcall(bytes.concat(this.verify.selector, evidence));
        if (!ok) assembly ("memory-safe") { revert(add(reply, 32), mload(reply)) }
        Outcome memory out = abi.decode(reply, (Outcome));
        result = out.result;
        accepted = result;
        emit Endorsed(result.blockRoot, out.endorsed, out.support, out.endorsing);
        emit Advanced(result.blockRoot, result.height, result.stateRoot, result.nativeTimeMs);
    }
}
