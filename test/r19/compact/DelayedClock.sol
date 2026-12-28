// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {FinalizedState, IStateBridge} from "../state/IStateBridge.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {CompactLink} from "./CompactLink.sol";
import {DelayOpenings} from "./DelayOpenings.sol";

/// Isolated 30-second fixture. An exact native target T has already realized E.
/// Count included votes on T at either of its two native justification steps.
/// Only E is published. All signed frames must use the same, prior-authorized day.
contract DelayedClock is IStateBridge {
    using NativeRoster for NativeRoster.Day;

    error BadBootstrap();
    error BadLink();
    error BadFrame();
    error BadRoster();
    error BadVote();
    error BadRealization();
    error NoEndorsement();

    struct Link {
        CompactLink.Point selected;
        CompactLink.Point parent;
        bytes[2] ancestry;
        NativeRoster.Entry[] current;
        bytes[] parentProofs;
        bytes[] boundaries;
        NativeEvidence.Frame[] suffix;
    }

    struct Window {
        uint64 epoch;
        bytes32 checkpoint;
        bytes32 seed;
        uint32 seen;
    }

    struct Work {
        uint64 height;
        uint64 slot;
        uint64 t;
        uint32 day;
        bytes32 tip;
        bytes32 mix;
        bytes32 nextSeed;
        bytes32 target;
        Ffg.State ffg;
        Window prior;
        Window current;
        bool endorsed;
    }

    event Realized(uint64 indexed epoch, bytes32 indexed root, uint64 targetEpoch, bytes32 targetRoot);
    event Endorsed(uint64 indexed epoch, bytes32 indexed root, uint64 weight, uint64 step, uint32 participants);
    event Authorized(uint32 indexed day, bytes32 root, bytes32 origin);

    uint64 private constant T0 = 20746 * 86400000;
    bytes32 private constant GENESIS = 0xccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427;
    bytes32 private constant HELPER = 0xedc23ed5ebd4d5eb4e5b71abf845e1cd855ee61dc61a9d9953133d640ca09688;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    NativeEvidence public immutable verifier;
    DelayOpenings public immutable openings;
    bytes32[18] public schedule;
    mapping(uint32 => bytes32) public authorized;
    mapping(uint32 => NativeRoster.Day) private rosters;
    mapping(uint64 => mapping(bytes32 => bool)) private participants;
    mapping(uint64 => bytes32) private observed;
    FinalizedState private accepted;

    constructor(CompactLink.Start memory start, DelayOpenings helper) {
        if (block.chainid != 31337 || keccak256(abi.encode(start)) != GENESIS || address(helper).codehash != HELPER) {
            revert BadBootstrap();
        }
        NativeEvidence checker = new NativeEvidence();
        if (checker.anchor(start.header, start.state) != start.root) revert BadBootstrap();
        verifier = checker;
        openings = helper;
        bootstrap = keccak256(abi.encode(keccak256("6529.DelayedClock.v1"), GENESIS, HELPER));
        network = start.state.networkId;
        schedule = start.schedule;
        accepted = _record(start.state, start.root, 0);
        authorized[20746] = accepted.rosterRoot;
        emit Authorized(20746, accepted.rosterRoot, accepted.blockRoot);
    }

    function latest() external view returns (FinalizedState memory) {
        return accepted;
    }

    function installed(uint32 day) external view returns (bytes32) {
        return rosters[day].root;
    }

    function _day(uint64 slot) private pure returns (uint32) {
        if (slot >= 18 * 2880) revert BadFrame();
        // At most 17 additional days.
        // forge-lint: disable-next-line(unsafe-typecast)
        return 20746 + uint32(slot / 2880);
    }

    function _fields(StateFields memory s, uint64 slot) private view {
        uint32 version = _day(slot) - 20745;
        if (
            s.networkId != network || s.epoch != slot / 8 || s.height > slot || s.nativeTime != T0 + slot * 30000
                || s.rosterRoot == 0 || s.ruleVersion != version || s.ruleScheduleRoot != schedule[version - 1]
        ) revert BadFrame();
        if (slot % 2880 < 2640) {
            if (s.nextRosterRoot != 0 || s.nextRosterHeight != 0) revert BadRoster();
        } else if (s.nextRosterRoot == 0 || s.nextRosterHeight != (slot / 2880 + 1) * 2880) {
            revert BadRoster();
        }
    }

    function _record(StateFields memory s, bytes32 root, uint64 slot) private view returns (FinalizedState memory) {
        _fields(s, slot);
        return FinalizedState(
            network,
            root,
            StateV2.hash(s),
            s.epoch,
            slot,
            s.height,
            s.nativeTime,
            s.ruleVersion,
            s.ruleScheduleRoot,
            s.rosterRoot,
            keccak256(abi.encode(bootstrap, s.rosterRoot, s.nextRosterRoot, s.nextRosterHeight, s.ruleScheduleRoot)),
            1
        );
    }

    function _point(CompactLink.Point calldata p) private view returns (FinalizedState memory) {
        StateFields calldata s = p.state;
        if (s.height == 0 || p.fieldsHash == 0 || s.nativeTime < T0) revert BadFrame();
        bytes32 root = keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), StateV2.hash(s), p.fieldsHash));
        return _record(s, root, (s.nativeTime - T0) / 30000);
    }

    function _list(uint32 day, bytes32 root, NativeRoster.Entry[] calldata entries)
        private
        returns (NativeRoster.Day storage d)
    {
        if (root == 0 || authorized[day] != root) revert BadRoster();
        d = rosters[day];
        if (d.root == 0) d.install(day, root, entries);
        else if (d.root != root || entries.length != 0) revert BadRoster();
    }

    function _bound(NativeRoster.Day storage d, uint8 size, uint32 bits) private view returns (uint64 upper) {
        if (size == 0) {
            if (bits != 0) revert BadRoster();
            return 0;
        }
        if (d.root == 0 || size != (d.ids.length + 7) / 8 || bits >> d.ids.length != 0) revert BadRoster();
        for (uint256 j; j < d.ids.length; ++j) {
            if ((bits >> j) & 1 == 1 && d.active[j]) upper += d.weights[j];
        }
    }

    function _participation(uint64 t, DelayOpenings.Base memory b, NativeRoster.Day storage d) private {
        if (
            b.ffg.previousWeight > _bound(d, b.size[5], b.seen[5])
                || b.ffg.currentWeight > _bound(d, b.size[6], b.seen[6])
        ) revert BadVote();
        if (t < 720) return;
        // Three possible proposer windows cover T-7 through T-2.
        for (uint64 i; i < 6; ++i) {
            uint64 e = t - 7 + i;
            if (e < b.ffg.oldestEpoch) {
                if (b.size[i] != 0) revert BadRoster();
                continue;
            }
            bytes32 tag = keccak256(abi.encode(b.size[i], b.seen[i]));
            if (observed[e] != 0) {
                if (observed[e] != tag) revert BadRoster();
                continue;
            }
            observed[e] = tag;
            if (b.size[i] == 0) continue;
            NativeRoster.Day storage old = rosters[_day(e * 8)];
            _bound(old, b.size[i], b.seen[i]);
            for (uint256 j; j < old.ids.length; ++j) {
                if ((b.seen[i] >> j) & 1 == 1) participants[e][old.ids[j]] = true;
            }
        }
    }

    function _vote(Work memory w, NativeRoster.Day storage d, bytes memory item, bytes calldata point)
        private
        view
        returns (bytes32)
    {
        if (item.length < 256) revert BadVote();
        // The first eight bytes are the duty slot.
        // forge-lint: disable-next-line(unsafe-typecast)
        uint64 duty = uint64(bytes8(item));
        uint64 e = duty / 8;
        if (duty >= w.slot || e < w.ffg.oldestEpoch || (e != w.current.epoch && e != w.prior.epoch)) revert BadVote();
        Window memory v = e == w.current.epoch ? w.current : w.prior;
        uint32[] memory positions = d.committee(network, duty, v.seed);
        bytes[] memory keys = new bytes[](positions.length);
        for (uint256 i; i < positions.length; ++i) {
            keys[i] = d.keys[d.ids[positions[i]]];
        }
        NativeEvidence.Vote memory vote = verifier.voteEvidence(item, point, network, d.root, keys);
        uint64 active;
        for (uint256 i; i < positions.length; ++i) {
            if ((vote.participants >> i) & 1 == 0) continue;
            uint32 index = positions[i];
            uint32 bit = uint32(1) << index;
            if ((v.seen & bit) != 0) continue;
            // Native first inclusion consumes the key even when it earns no credit.
            v.seen |= bit;
            if (d.active[index]) active += d.weights[index];
        }
        if (vote.target == v.checkpoint) {
            Ffg.count(w.ffg, w.current.epoch, e, Ffg.Point(vote.sourceEpoch, vote.source), active);
        }
        return vote.digest;
    }

    function _signed(Work memory w, NativeRoster.Day storage d, NativeEvidence.Frame calldata frame) private view {
        StateFields calldata s = frame.state;
        _fields(s, w.slot);
        if (s.height != w.height + 1 || s.rosterRoot != d.root || s.epoch != w.current.epoch) revert BadFrame();
        bytes32 id = bytes32(frame.signedBlock[92:124]);
        d.proposer(network, w.slot, w.current.seed, id, participants, s.ruleVersion, w.ffg.oldestEpoch);
        bytes[] memory items;
        (w.tip, w.mix, items) = verifier.blockEvidence(frame, w.tip, w.mix, d.keys[id]);
        // A missed start retains the last actual block at or before the boundary.
        if (w.slot % 8 == 0) w.current.checkpoint = w.tip;
        bytes32[] memory digests = new bytes32[](items.length);
        for (uint256 i; i < items.length; ++i) {
            digests[i] = _vote(w, d, items[i], frame.votePoints[i]);
            for (uint256 j; j < i; ++j) {
                if (digests[j] == digests[i]) revert BadVote();
            }
        }
        w.height = s.height;
    }

    function _transition(Work memory w, NativeRoster.Day storage d) private {
        uint64 completed = w.current.epoch;
        Ffg.Weights memory weights = Ffg.Weights(d.w, d.x, d.f, true);
        Ffg.State memory n = Ffg.step(w.ffg, completed, w.prior.checkpoint, w.current.checkpoint, weights, weights);
        if (completed >= w.t) {
            // On the second step T can qualify and be superseded by T+1
            // in the same native step. Check its actual input weight and
            // checkpoint separately, then compare the entire realized state.
            bool late = completed > w.t;
            Window memory votes = late ? w.prior : w.current;
            uint64 eligible = late ? w.ffg.previousWeight : w.ffg.currentWeight;
            if (votes.epoch != w.t || votes.checkpoint != w.target || w.endorsed) revert BadLink();
            if (Ffg.justified(eligible, weights)) {
                if (n.bits & (late ? 2 : 1) == 0) revert NoEndorsement();
                w.endorsed = true;
                emit Endorsed(w.t, w.target, eligible, completed + 1, votes.seen);
            }
        }
        Ffg.retain(n, Ffg.retentionFloor(completed + 1, 2, completed + 1 < 720 ? 0 : 4));
        w.ffg = n;
        w.prior = w.current;
        w.current = Window(completed + 1, w.tip, w.nextSeed, 0);
        w.nextSeed = w.mix;
    }

    function _suffix(Work memory w, NativeRoster.Day storage d, Link calldata link, FinalizedState memory e) private {
        if (
            link.suffix.length < 2 || link.suffix.length > 17 || link.boundaries.length < 2
                || link.boundaries.length > 3
        ) revert BadLink();
        uint256 boundaries;
        for (uint256 i; i < link.suffix.length; ++i) {
            NativeEvidence.Frame calldata frame = link.suffix[i];
            if (frame.signedBlock.length < 422) revert BadFrame();
            uint64 next = uint64(bytes8(frame.signedBlock[44:]));
            if (next <= w.slot || _day(next) != w.day || (i == 0 && next != w.t * 8)) revert BadFrame();
            if (
                link.selected.state.nextRosterRoot != 0
                    && frame.state.nextRosterRoot != link.selected.state.nextRosterRoot
            ) {
                revert BadRoster();
            }
            bool entering = next / 8 != w.current.epoch;
            if (entering) {
                if (next / 8 != w.current.epoch + 1 || boundaries >= link.boundaries.length) revert BadLink();
                // Votes in this very block do not enter this transition.
                _transition(w, d);
            }
            w.slot = next;
            _signed(w, d, frame);
            if (entering) {
                openings.realized(w.tip, link.boundaries[boundaries++], w.ffg);
                if (i == 0) {
                    if (w.ffg.finalized.epoch != e.epoch || w.ffg.finalized.root != e.blockRoot) {
                        revert BadRealization();
                    }
                    w.target = w.tip;
                    emit Realized(e.epoch, e.blockRoot, w.t, w.tip);
                }
                if (w.endorsed && i + 1 != link.suffix.length) revert BadLink();
            }
        }
        if (!w.endorsed || boundaries != link.boundaries.length) revert NoEndorsement();
    }

    function advance(bytes calldata evidence) external returns (FinalizedState memory result) {
        (bool ok, bytes memory reply) = address(this).call(bytes.concat(this.verify.selector, evidence));
        if (!ok) assembly ("memory-safe") { revert(add(reply, 32), mload(reply)) }
        result = abi.decode(reply, (FinalizedState));
    }

    function verify(Link calldata link) external returns (FinalizedState memory e) {
        if (msg.sender != address(this) || block.chainid != 31337) revert BadLink();
        e = _point(link.selected);
        FinalizedState memory p = _point(link.parent);
        Work memory w;
        w.day = _day(e.slot);
        w.t = p.epoch + 1;
        if (
            e.slot % 8 != 0 || e.epoch <= accepted.epoch || e.height <= accepted.height || w.t < e.epoch + 2
                || w.t > e.epoch + 4 || _day(p.slot) != w.day || p.height <= e.height
                || p.height - e.height > p.slot - e.slot || p.rosterRoot != e.rosterRoot
        ) revert BadLink();
        bytes32 next = link.selected.state.nextRosterRoot;
        if (next != 0 && link.parent.state.nextRosterRoot != next) revert BadRoster();
        NativeRoster.Day storage d = _list(w.day, e.rosterRoot, link.current);
        DelayOpenings.Base memory b =
            openings.base(accepted, e, link.selected.state, p, link.parent.state, link.ancestry, link.parentProofs);
        _participation(w.t, b, d);
        w.height = p.height;
        w.slot = p.slot;
        w.tip = p.blockRoot;
        w.ffg = b.ffg;
        w.prior = Window(w.t - 2, b.prior, bytes32(0), b.seen[5]);
        w.current = Window(w.t - 1, b.current, b.seeds[0], b.seen[6]);
        w.nextSeed = b.seeds[1];
        w.mix = b.seeds[2];
        _suffix(w, d, link, e);
        if (next != 0) {
            bytes32 existing = authorized[w.day + 1];
            if (existing == 0) {
                authorized[w.day + 1] = next;
                emit Authorized(w.day + 1, next, e.blockRoot);
            } else if (existing != next) {
                revert BadRoster();
            }
        }
        accepted = e;
        emit Advanced(e.blockRoot, e.height, e.stateRoot, e.nativeTimeMs);
    }
}
