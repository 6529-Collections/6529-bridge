// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {NativeHistory} from "../state/NativeHistory.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {IStateBridge, FinalizedState} from "../state/IStateBridge.sol";
import {BlsWindow} from "./BlsWindow.sol";
import {NativeShs} from "./NativeShs.sol";
import {RotationRoster} from "./RotationRoster.sol";
import {RotationDuties} from "./RotationDuties.sol";
import {RotationOpenings} from "./RotationOpenings.sol";
import {ShsOpenings} from "./ShsOpenings.sol";
import {ShsLink as Short} from "./ShsLink.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";
import {TrialHistory} from "./TrialHistory.sol";

/// Three direct updates over the registered synthetic rotation.
/// Only the old roster authenticates the fixing block. A last-slot
/// parent is a candidate continuation, never the accepted checkpoint.
/// New duty assignments take effect atomically with a verified successor.
contract RotationLink is IStateBridge {
    error BadStart();
    error BadSequence();
    error BadProof();
    error BadFinality();

    struct Carry {
        bytes32 parent;
        RotationDuties.Setup assignment;
        Wire.Frame first;
        Short.Link next;
    }

    struct Candidate {
        Short.Work work;
        bytes32 middle;
    }

    struct Period {
        uint64 epoch;
        bytes32 roster;
        bytes32 upcoming;
        uint32 mask;
    }

    event Endorsed(bytes32 indexed selected, bytes32 indexed target, uint64 support, uint64 endorsing);
    event Qualified(bytes32 indexed parent, bytes32 indexed fixingRoot);
    event Carried(uint64 indexed duty, uint32 indexed voter, uint64 beforeWeight, uint64 afterWeight);

    uint32 private constant FIRST = 20747;
    uint32 private constant SECOND = 20748;
    BlsWindow public immutable prefix;
    RotationDuties public immutable duties;
    RotationRoster public immutable lists;
    RotationOpenings public immutable openings;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    bytes32 public immutable origin;
    bytes32 public transition;
    mapping(bytes32 => Candidate) private candidates;
    FinalizedState private accepted;

    constructor(
        BlsWindow w,
        NativeShs v,
        RotationRoster cache,
        RotationOpenings proofs,
        bytes32 pin,
        Wire.Prior memory prior
    ) {
        (bytes32 root, uint64 e, uint64 slot, uint64 height, uint32 rule,) = w.latest();
        bytes32 expected = keccak256(
            abi.encode(keccak256("6529.RotationLink.v1"), w.plan(), address(cache).codehash, address(proofs).codehash)
        );
        if (
            block.chainid != 31337 || expected != pin || w.grantPin() != 0 || w.height() != 287 || w.slot() != 287
                || e != 33 || height != 264 || slot != 264 || rule != 1 || prior.state.height != 264
                || prior.state.nextRosterHeight != 288 || prior.state.nextRosterRoot != w.authorized(FIRST)
                || Wire.blockRoot(prior.state, prior.fieldsHash) != root
        ) revert BadStart();
        prefix = w;
        lists = cache;
        duties = new RotationDuties(w, v, cache);
        openings = proofs;
        bootstrap = pin;
        network = w.network();
        origin = root;
        accepted = _record(prior.state, root);
    }

    /// The caller supplies public data. Only the prior finalized state
    /// authorizes the initial grants. Day two is handled inside advance.
    function install(RotationDuties.Setup calldata setup) external {
        if (block.chainid != 31337 || accepted.height != 264 || setup.grants.day != FIRST || setup.entries.length != 6)
        {
            revert BadSequence();
        }
        duties.install(origin, prefix.head(), setup);
    }

    function latest() external view returns (FinalizedState memory) {
        return accepted;
    }

    function _record(StateFields memory s, bytes32 root) private pure returns (FinalizedState memory) {
        return FinalizedState(
            s.networkId,
            root,
            StateV2.hash(s),
            s.epoch,
            s.height,
            s.height,
            s.nativeTime,
            s.ruleVersion,
            s.ruleScheduleRoot,
            s.rosterRoot,
            s.txHistoryAcc,
            5
        );
    }

    function _check(StateFields calldata s, uint64 slot, bytes32 roster, bytes32 upcoming) private view {
        uint32 rule = slot < 576 ? 2 : 3;
        if (
            slot < 552 || slot > 616 || s.networkId != network || s.epoch != slot / 8 || s.height != slot
                || s.nativeTime != 20746 * 86400000 + slot * 300000 || s.ruleVersion != rule
                || s.ruleScheduleRoot != prefix.schedule(rule - 1) || roster == 0 || s.rosterRoot != roster
                || s.nextRosterRoot != upcoming || s.nextRosterHeight != (rule == 2 ? 576 : 0)
                || (rule == 2) != (upcoming != 0)
        ) revert BadProof();
    }

    function _ancestor(
        bytes32 root,
        uint64 height,
        FinalizedState memory end,
        StateFields calldata s,
        bytes calldata path
    ) private view {
        FinalizedState memory prior;
        prior.network = network;
        prior.height = height;
        prior.blockRoot = root;
        if (root == 0 || !NativeHistory.verify(prior, end, s, path)) revert BadProof();
    }

    function _weight(bytes32 roster, uint32 bits) private view returns (uint64 total) {
        uint256 count = lists.ids(roster).length;
        if (bits >> count != 0) revert BadFinality();
        for (uint32 i; i < count; ++i) {
            if (bits & (uint32(1) << i) != 0) total += lists.activeWeight(roster, i);
        }
    }

    /// Resolve participation across the old and new lists by native key ID.
    /// Rule 2 had already pruned everything before epoch 70.
    function _window(uint32[4] memory history, bytes32 incoming) private view returns (uint32 eligible) {
        bytes32[] memory beforeIds = lists.ids(duties.roster(FIRST));
        bytes32[] memory ids = lists.ids(incoming);
        eligible = history[2] | history[3];
        uint32 earlier = history[0] | history[1];
        for (uint32 i; i < ids.length; ++i) {
            for (uint32 j; j < beforeIds.length; ++j) {
                if (ids[i] == beforeIds[j] && earlier & (uint32(1) << j) != 0) eligible |= uint32(1) << i;
            }
        }
    }

    function _open(Short.Link calldata proof, Period memory period, FinalizedState memory selected)
        private
        view
        returns (Short.Work memory w)
    {
        uint64 e = period.epoch;
        _check(proof.parent.state, selected.height + 15, period.roster, period.upcoming);
        FinalizedState memory p =
            _record(proof.parent.state, Wire.blockRoot(proof.parent.state, proof.parent.fieldsHash));
        if (e == 69) {
            _ancestor(origin, 264, selected, proof.selected.state, proof.paths[0]);
            _ancestor(prefix.head(), 287, selected, proof.selected.state, proof.paths[1]);
        } else {
            _ancestor(accepted.blockRoot, accepted.height, selected, proof.selected.state, proof.paths[0]);
            _ancestor(transition, 576, selected, proof.selected.state, proof.paths[1]);
        }
        _ancestor(selected.blockRoot, selected.height, p, proof.parent.state, proof.paths[2]);
        _ancestor(proof.middle, selected.height + 8, p, proof.parent.state, proof.paths[3]);
        (ShsOpenings.Base memory b, uint32[4] memory history) = openings.rotationBase(p.blockRoot, e, proof.proofs);
        if (e == 74) period.mask = _window(history, period.roster);
        w.totals = lists.weights(period.roster);
        Ffg.State memory f = b.ffg;
        if (
            f.current.epoch != e || f.current.root != selected.blockRoot || f.finalized.epoch >= e
                || f.oldestEpoch != (e == 69 ? 69 : 70) || f.bits & 1 == 0
                || f.previousWeight != _weight(period.roster, b.prior)
                || f.currentWeight != _weight(period.roster, b.seen) || !Ffg.justified(f.previousWeight, w.totals)
        ) revert BadFinality();
        w.ffg = f;
        w.history = TrialHistory.openAt(p.height, proof.parent.state.txHistoryAcc, proof.peaks);
        w.head = p.blockRoot;
        w.target = proof.middle;
        w.mix = b.mix;
        w.seed = b.previousSeed;
        w.nextSeed = b.seed;
        w.seen = b.seen;
    }

    function _one(
        Short.Work memory w,
        Wire.Frame calldata f,
        uint64 slot,
        Ffg.Point memory earlier,
        Period memory period
    ) private view returns (Short.Work memory, uint64) {
        _check(f.state, slot, period.roster, period.upcoming);
        return openings.step(duties, w, f, earlier, period.mask);
    }

    function _verify(Short.Link calldata proof, uint64 epoch, bool extra)
        private
        returns (FinalizedState memory selected)
    {
        bool old = epoch == 69;
        if (proof.suffix.length != (old ? 8 : 9)) revert BadSequence();
        Period memory period =
            Period(epoch, duties.roster(old ? FIRST : SECOND), proof.selected.state.nextRosterRoot, 0);
        _check(proof.selected.state, epoch * 8, period.roster, period.upcoming);
        selected = _record(proof.selected.state, Wire.blockRoot(proof.selected.state, proof.selected.fieldsHash));
        if (extra && selected.blockRoot != accepted.blockRoot) revert BadProof();
        Short.Work memory w = _open(proof, period, selected);
        uint64 t = (epoch + 2) * 8;
        uint64 support;
        (w, support) = _one(w, proof.suffix[0], t, Ffg.Point(epoch, selected.blockRoot), period);
        bytes32 target = w.head;
        Ffg.Point memory middle = Ffg.Point(epoch + 1, proof.middle);
        uint64 endorsing;
        for (uint64 i = 1; i < proof.suffix.length; ++i) {
            (w, endorsing) = _one(w, proof.suffix[i], t + i, middle, period);
        }
        if (old) {
            // The new roster does not sign any evidence used to accept
            // the fixing block. Count only votes included by slot 575.
            endorsing = w.ffg.currentWeight;
            if (!Ffg.justified(endorsing, w.totals)) revert BadFinality();
            if (candidates[w.head].middle != 0) revert BadSequence();
            candidates[w.head] = Candidate(w, proof.middle);
            emit Qualified(w.head, selected.blockRoot);
        }
        emit Endorsed(selected.blockRoot, target, support, endorsing);
    }

    function _rotate(Carry calldata input) private returns (FinalizedState memory) {
        Candidate storage pending = candidates[input.parent];
        if (
            pending.middle == 0 || input.assignment.grants.day != SECOND || input.assignment.entries.length != 5
                || input.assignment.grants.rosterRoot == 0 || input.first.vote.length == 0
        ) revert BadSequence();
        Short.Work memory w = pending.work;
        if (w.head != input.parent || w.ffg.finalized.root != accepted.blockRoot || w.ffg.finalized.epoch != 69) {
            revert BadSequence();
        }
        duties.install(accepted.blockRoot, w.head, input.assignment);
        Period memory p = Period(72, duties.roster(SECOND), 0, 0);
        uint64 beforeWeight;
        (w, beforeWeight) = _one(w, input.first, 576, Ffg.Point(70, pending.middle), p);
        emit Carried(575, input.first.voter, beforeWeight, w.ffg.previousWeight);
        transition = w.head;
        return this.process(input.next);
    }

    /// If a different valid ending leads to the next finalized checkpoint,
    /// anybody can prove it against the same fixed origin. This can never
    /// move the checkpoint or pay an update reward.
    function qualify(Short.Link calldata proof) external {
        if (block.chainid != 31337 || accepted.height != 552) revert BadSequence();
        this.process(proof);
    }

    function process(Short.Link calldata proof) external returns (FinalizedState memory) {
        if (msg.sender != address(this)) revert BadSequence();
        uint64 height = accepted.height;
        bool extra = height == 552 && transition == 0;
        uint64 epoch = height == 264 || extra ? 69 : height == 552 ? 73 : 74;
        return _verify(proof, epoch, extra);
    }

    function rotate(Carry calldata input) external returns (FinalizedState memory) {
        if (msg.sender != address(this)) revert BadSequence();
        return _rotate(input);
    }

    function advance(bytes calldata evidence) external returns (FinalizedState memory result) {
        if (block.chainid != 31337 || evidence.length < 2 || evidence.length > 131072) revert BadSequence();
        uint64 height = accepted.height;
        uint8 tag = uint8(evidence[0]);
        if (!((height == 264 && tag == 1) || (height == 552 && tag == 2) || (height == 584 && tag == 3))) {
            revert BadSequence();
        }
        bytes4 selector = tag == 2 ? this.rotate.selector : this.process.selector;
        (bool ok, bytes memory value) = address(this).call(bytes.concat(selector, evidence[1:]));
        if (!ok) assembly ("memory-safe") { revert(add(value, 32), mload(value)) }
        result = abi.decode(value, (FinalizedState));
        accepted = result;
        emit Advanced(result.blockRoot, result.height, result.stateRoot, result.nativeTimeMs);
    }
}
