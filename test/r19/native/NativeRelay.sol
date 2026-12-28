// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";
import {NativeEvidence} from "./NativeEvidence.sol";
import {NativeRoster} from "./NativeRoster.sol";
import {NativeFfg as Ffg} from "./NativeFfg.sol";

/// One branch of the eight-slot devnet from a pinned genesis.
/// Any account may supply native proposals and included votes. Native
/// execution and key possession remain Validator responsibilities.
/// There is no fork choice or rollback in this single-branch test.
contract NativeRelay {
    using NativeRoster for NativeRoster.Day;
    error WrongBootstrap();
    error WrongBranch();
    error UnknownRoster();
    error MissingTransition();
    error InvalidVote();
    error NoFinality();

    struct Start {
        bytes32 files;
        bytes32 activation;
        bytes32 root;
        bytes32 releaseSha256;
        bytes32[18] schedule;
        bytes header;
        StateFields state;
    }

    struct Target {
        bytes32 root;
        uint64 slot;
        uint64 height;
        bytes32 nextRoster;
    }

    uint64 public constant T0 = 20746 * 86400000;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    bytes32 public immutable initialMix;
    NativeEvidence public immutable verifier;
    bytes32[18] public schedule;
    bytes32 public head;
    uint64 public height;
    uint64 public slot;
    bytes32 public mix;
    uint64 public backups;
    uint64 public skipped;
    Ffg.State internal state;
    mapping(uint32 => NativeRoster.Day) internal rosters;
    mapping(uint32 => bytes32) public authorized;
    mapping(uint32 => bytes32) public announced;
    mapping(uint64 => bytes32) internal mixes;
    mapping(uint64 => mapping(bytes32 => bool)) public seen;
    mapping(uint64 => Target) public targets;
    bytes32 private headNext;

    event Relayed(uint64 indexed height, uint64 indexed slot, bytes32 indexed root);
    event Finalized(uint64 indexed epoch, bytes32 indexed root, uint64 height);
    event RosterAuthorized(uint32 indexed day, bytes32 indexed root, bytes32 checkpoint);
    event ListOpened(uint32 indexed day, bytes32 indexed root, uint64 total, uint64 active, uint64 first);

    /// The external pin covers the network, genesis files, anchor, activation,
    /// release and each activated schedule root. Obtain it independently.
    constructor(bytes32 expected, Start memory start) {
        if (
            block.chainid != 31337 || keccak256(abi.encode(start)) != expected || start.files == 0
                || start.releaseSha256 == 0 || start.state.networkId == 0 || start.state.nativeTime != T0
                || start.state.ruleScheduleRoot != start.schedule[0]
                || start.activation
                    != keccak256(abi.encode(keccak256("6529.ChainActivation.v1"), start.state.networkId, start.root))
        ) {
            revert WrongBootstrap();
        }
        NativeEvidence evidence = new NativeEvidence();
        if (start.root == 0 || evidence.anchor(start.header, start.state) != start.root) revert WrongBootstrap();
        verifier = evidence;
        bootstrap = expected;
        network = start.state.networkId;
        initialMix = keccak256(abi.encode(keccak256("6529.ChainRandaoAnchor.v1"), network, start.files));
        mix = initialMix;
        head = start.root;
        for (uint256 i; i < 18; ++i) {
            if (start.schedule[i] == 0) revert WrongBootstrap();
            schedule[i] = start.schedule[i];
        }
        authorized[20746] = start.state.rosterRoot;
        emit RosterAuthorized(20746, start.state.rosterRoot, start.root);
    }

    /// Staging a list only reconstructs its root. Every use also requires
    /// authorization by a finalized checkpoint under the earlier roster.
    function openRoster(uint32 day, NativeRoster.Entry[] calldata entries) external {
        if (block.chainid != 31337) revert WrongBootstrap();
        bytes32 expected = day == 20746 ? authorized[day] : announced[day];
        NativeRoster.Day storage d = rosters[day];
        d.install(day, expected, entries);
        emit ListOpened(day, d.root, d.w, d.x, d.f);
    }

    function roster(uint32 day) external view returns (bytes32 root, uint256 seats, uint64 w, uint64 x, uint64 f) {
        NativeRoster.Day storage d = rosters[day];
        return (d.root, d.ids.length, d.w, d.x, d.f);
    }

    function finality() external view returns (Ffg.State memory) {
        return state;
    }

    function latest()
        external
        view
        returns (bytes32 root, uint64 epoch, uint64 atSlot, uint64 atHeight, uint32 rule, uint64 nativeTime)
    {
        Ffg.Point memory p = state.finalized;
        Target storage t = targets[p.epoch];
        if (block.chainid != 31337 || p.root == 0 || t.root != p.root) revert NoFinality();
        return (p.root, p.epoch, t.slot, t.height, _version(t.slot), T0 + t.slot * _slotMs());
    }

    // Compile-time schedule values. A relay instance has one clock and
    // accepts no timing parameters from submitted frames or its deployer.
    function _slotMs() internal pure virtual returns (uint64) {
        return 300000;
    }

    function _slotsPerDay() internal pure virtual returns (uint64) {
        return 288;
    }

    // Keep the 18-day bound a compile-time constant so the original
    // relay retains the same runtime bytecode.
    function _slotLimit() internal pure virtual returns (uint64) {
        return 18 * 288;
    }

    function _fixSlot() internal pure virtual returns (uint64) {
        return 264;
    }

    function _windowEpoch() internal pure virtual returns (uint64) {
        return 72;
    }

    function _day(uint64 atSlot) internal pure returns (uint32) {
        return 20745 + _version(atSlot);
    }

    function _version(uint64 atSlot) internal pure returns (uint32) {
        if (atSlot >= _slotLimit()) revert WrongBranch();
        // The preceding limit bounds the quotient at 17.
        // forge-lint: disable-next-line(unsafe-typecast)
        return uint32(1 + atSlot / _slotsPerDay());
    }

    function _seed(uint64 epoch) private view returns (bytes32) {
        if (epoch < 2) return initialMix;
        bytes32 seed = mixes[epoch - 2];
        if (seed == 0) revert WrongBranch();
        return seed;
    }

    function _dayFor(uint64 atSlot) private view returns (NativeRoster.Day storage d) {
        uint32 day = _day(atSlot);
        d = rosters[day];
        if (d.root == 0 || d.root != authorized[day]) revert UnknownRoster();
    }

    function _totals(uint64 epoch) private view returns (Ffg.Weights memory) {
        NativeRoster.Day storage d = _dayFor(epoch * 8);
        return Ffg.Weights(d.w, d.x, d.f, true);
    }

    function _finalize(Ffg.Point memory p) private {
        Target storage t = targets[p.epoch];
        if (p.root == 0 || t.root != p.root) revert NoFinality();
        emit Finalized(p.epoch, p.root, t.height);
        if (t.nextRoster == 0) return;
        uint32 day = _day(t.slot) + 1;
        if (t.nextRoster != announced[day]) revert MissingTransition();
        if (authorized[day] == 0) {
            authorized[day] = t.nextRoster;
            emit RosterAuthorized(day, t.nextRoster, p.root);
        } else if (authorized[day] != t.nextRoster) {
            revert MissingTransition();
        }
    }

    function _floor(uint64 epoch) internal pure returns (uint64) {
        return Ffg.retentionFloor(epoch, 2, epoch < _windowEpoch() ? 0 : 4);
    }

    function _advance(uint64 nextSlot, Ffg.State memory s) private returns (Ffg.State memory) {
        Ffg.Ranges memory ranges = Ffg.slotEpochs(slot, nextSlot, _floor(nextSlot / 8));
        for (uint64 e = ranges.firstWritten; e < ranges.endWritten; ++e) {
            targets[e] = Target(head, slot, height, headNext);
        }
        for (uint64 c = ranges.firstProcessed; c < ranges.endProcessed; ++c) {
            mixes[c - 1] = mix;
            uint64 e = c - 1;
            uint64 before = e == 0 ? 0 : e - 1;
            Ffg.Point memory prior = s.finalized;
            s = Ffg.step(s, e, targets[before].root, targets[e].root, _totals(before), _totals(e));
            Ffg.retain(s, _floor(c));
            if (s.finalized.epoch != prior.epoch || s.finalized.root != prior.root) _finalize(s.finalized);
        }
        return s;
    }

    function _checkDay(StateFields calldata fields, uint64 nextSlot) internal {
        uint32 tomorrow = _day(nextSlot) + 1;
        if (nextSlot % _slotsPerDay() < _fixSlot()) {
            if (fields.nextRosterRoot != 0 || fields.nextRosterHeight != 0) revert MissingTransition();
        } else {
            if (
                fields.nextRosterRoot == 0
                    || fields.nextRosterHeight != (nextSlot / _slotsPerDay() + 1) * _slotsPerDay()
            ) {
                revert MissingTransition();
            }
            if (announced[tomorrow] == 0) announced[tomorrow] = fields.nextRosterRoot;
            else if (announced[tomorrow] != fields.nextRosterRoot) revert MissingTransition();
        }
        headNext = fields.nextRosterRoot;
    }

    function _vote(Ffg.State memory s, uint64 nowSlot, bytes memory raw, bytes calldata point)
        private
        returns (bytes32)
    {
        if (raw.length < 256) revert InvalidVote();
        // VoteItem starts with the big-endian eight-byte slot.
        // forge-lint: disable-next-line(unsafe-typecast)
        uint64 v = uint64(bytes8(raw));
        uint64 e = v / 8;
        if (v == 0 || v >= nowSlot || e + 2 <= nowSlot / 8 || e < s.oldestEpoch) revert InvalidVote();
        NativeRoster.Day storage d = _dayFor(v);
        uint32[] memory indices = d.committee(network, v, _seed(e));
        bytes[] memory keys = new bytes[](indices.length);
        for (uint256 i; i < indices.length; ++i) {
            keys[i] = d.keys[d.ids[indices[i]]];
        }
        NativeEvidence.Vote memory vote = verifier.voteEvidence(raw, point, network, d.root, keys);
        uint64 weight;
        for (uint256 i; i < indices.length; ++i) {
            if (((vote.participants >> i) & 1) == 0) continue;
            uint32 index = indices[i];
            bytes32 id = d.ids[index];
            if (seen[e][id]) continue;
            seen[e][id] = true;
            if (d.active[index]) weight += d.weights[index];
        }
        if (targets[e].root != 0 && targets[e].root == vote.target) {
            Ffg.count(s, nowSlot / 8, e, Ffg.Point(vote.sourceEpoch, vote.source), weight);
        }
        return vote.digest;
    }

    function _one(NativeEvidence.Frame calldata frame, Ffg.State memory s) private returns (Ffg.State memory) {
        bytes calldata raw = frame.signedBlock;
        if (raw.length < 422) revert WrongBranch();
        uint64 nextSlot = uint64(bytes8(raw[44:]));
        StateFields calldata fields = frame.state;
        if (
            nextSlot <= slot || nextSlot - slot > _slotsPerDay() || nextSlot >= _slotLimit()
                || fields.networkId != network || fields.ruleVersion != _version(nextSlot)
                || fields.ruleScheduleRoot != schedule[fields.ruleVersion - 1] || fields.height != height + 1
                || fields.epoch != nextSlot / 8 || fields.nativeTime != T0 + nextSlot * _slotMs()
        ) {
            revert WrongBranch();
        }
        s = _advance(nextSlot, s);
        NativeRoster.Day storage d = _dayFor(nextSlot);
        if (fields.rosterRoot != d.root) revert UnknownRoster();
        bytes32 id = bytes32(raw[92:124]);
        if (d.proposer(network, nextSlot, _seed(fields.epoch), id, seen, fields.ruleVersion, s.oldestEpoch)) ++backups;
        (bytes32 root, bytes32 newMix, bytes[] memory items) = verifier.blockEvidence(frame, head, mix, d.keys[id]);
        _checkDay(fields, nextSlot);
        bytes32[] memory used = new bytes32[](items.length);
        for (uint256 i; i < items.length; ++i) {
            used[i] = _vote(s, nextSlot, items[i], frame.votePoints[i]);
            for (uint256 j; j < i; ++j) {
                if (used[i] == used[j]) revert InvalidVote();
            }
        }
        skipped += nextSlot - slot - 1;
        mix = newMix;
        slot = nextSlot;
        head = root;
        height = fields.height;
        emit Relayed(height, slot, head);
        return s;
    }

    function relay(NativeEvidence.Frame[] calldata frames) public virtual {
        if (block.chainid != 31337 || frames.length == 0) revert WrongBranch();
        Ffg.State memory s = state;
        for (uint256 i; i < frames.length; ++i) {
            s = _one(frames[i], s);
        }
        state = s;
    }
}
