// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {FinalizedState, IStateBridge} from "../state/IStateBridge.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {LinkProofs} from "./LinkProofs.sol";

/// Experimental verifier for regular native finality under the pinned devnet.
/// T must have already realized E before T's ordinary voters sign. The signed
/// suffix is used to verify those counted votes. It cannot choose E.
/// Assumes native FFG safety, independently authenticated old roster keys and
/// at least one fully validating honest signer in each counted endorsement.
contract CompactLink is IStateBridge {
    using NativeRoster for NativeRoster.Day;

    error BadBootstrap();
    error BadSequence();
    error BadRoster();
    error BadBlock();
    error BadLink();
    error BadVote();

    struct Start {
        bytes32 files;
        bytes32 activation;
        bytes32 root;
        bytes32 releaseSha256;
        bytes32[18] schedule;
        bytes header;
        StateFields state;
    }

    struct Point {
        bytes32 fieldsHash;
        StateFields state;
    }

    struct Link {
        Point selected;
        Point parent;
        bytes ancestry;
        NativeRoster.Entry[] current;
        NativeRoster.Entry[] successor;
        bytes[] proofs;
        NativeEvidence.Frame[] suffix;
    }

    struct Work {
        uint64 height;
        uint64 slot;
        uint64 epoch;
        bytes32 tip;
        bytes32 target;
        uint32 seen;
        uint64 endorsedEpoch;
        LinkProofs.Base base;
    }

    event Justified(
        uint64 indexed epoch, bytes32 indexed root, uint64 weight, uint64 total, uint64 active, uint64 first
    );
    event Realized(uint64 indexed epoch, bytes32 indexed root, bytes32 parent, bytes32 witness);
    event Authorized(uint32 indexed day, bytes32 indexed root, bytes32 indexed origin);
    uint64 internal constant T0 = 20746 * 86400000;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    NativeEvidence public immutable verifier;
    LinkProofs public immutable openings;
    bytes32[18] public schedule;
    mapping(uint32 => bytes32) public authorized;
    mapping(uint32 => NativeRoster.Day) internal rosters;
    mapping(uint64 => mapping(bytes32 => bool)) private seen;
    mapping(uint64 => bytes32) private observed;
    FinalizedState internal accepted;

    /// This verifier is local only. A separate finite replay may specify
    /// its own test destination and require an exact recorded endpoint.
    function _destination() internal pure virtual returns (uint256) {
        return 31337;
    }

    constructor(bytes32 expected, Start memory start, Point memory initial, LinkProofs helper) {
        bool genesis = initial.state.height == 0;
        if (address(helper).code.length == 0) revert BadBootstrap();
        bytes32 pin = keccak256(
            abi.encode(
                keccak256("6529.RealizedLink.v1"),
                keccak256(abi.encode(start)),
                keccak256(abi.encode(initial)),
                address(helper).codehash
            )
        );
        if (
            block.chainid != _destination() || pin != expected || start.files == 0 || start.releaseSha256 == 0
                || start.state.networkId == 0 || start.state.nativeTime != T0
                || start.state.ruleScheduleRoot != start.schedule[0]
                || start.activation
                    != keccak256(abi.encode(keccak256("6529.ChainActivation.v1"), start.state.networkId, start.root))
        ) revert BadBootstrap();
        NativeEvidence check = new NativeEvidence();
        if (start.root == 0 || check.anchor(start.header, start.state) != start.root) revert BadBootstrap();
        for (uint256 i; i < 18; ++i) {
            if (start.schedule[i] == 0) revert BadBootstrap();
            schedule[i] = start.schedule[i];
        }
        verifier = check;
        openings = helper;
        network = start.state.networkId;
        bootstrap = expected;
        if (genesis) {
            if (initial.fieldsHash != 0 || StateV2.hash(initial.state) != StateV2.hash(start.state)) {
                revert BadBootstrap();
            }
            accepted = _record(start.state, start.root);
        } else {
            accepted = _point(initial);
        }
        uint32 day = _day(accepted.slot);
        authorized[day] = accepted.rosterRoot;
        emit Authorized(day, accepted.rosterRoot, accepted.blockRoot);
        _authorize(accepted, initial.state.nextRosterRoot);
    }

    function latest() external view returns (FinalizedState memory) {
        return accepted;
    }

    function _slotMs() internal pure virtual returns (uint64) {
        return 300000;
    }

    function _day(uint64 slot) internal pure virtual returns (uint32) {
        if (slot >= 18 * 288) revert BadBlock();
        // The check bounds the result to 20746..20763.
        // forge-lint: disable-next-line(unsafe-typecast)
        return 20746 + uint32(slot / 288);
    }

    function _fields(StateFields memory s, uint64 slot) internal view virtual {
        uint32 version = _day(slot) - 20745;
        if (
            s.networkId != network || s.epoch != slot / 8 || s.height > slot || s.nativeTime != T0 + slot * 300000
                || s.rosterRoot == 0 || s.ruleVersion != version || s.ruleScheduleRoot != schedule[version - 1]
        ) revert BadBlock();
        if (slot % 288 < 264) {
            if (s.nextRosterRoot != 0 || s.nextRosterHeight != 0) revert BadBlock();
        } else if (s.nextRosterRoot == 0 || s.nextRosterHeight != (slot / 288 + 1) * 288) {
            revert BadBlock();
        }
    }

    function _record(StateFields memory s, bytes32 root) private view returns (FinalizedState memory) {
        uint64 slot = s.epoch * 8;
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

    function _point(Point memory p) private view returns (FinalizedState memory) {
        if (p.state.height == 0 || p.fieldsHash == 0) revert BadBlock();
        bytes32 root =
            keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), StateV2.hash(p.state), p.fieldsHash));
        return _record(p.state, root);
    }

    function _authorize(FinalizedState memory e, bytes32 next) private {
        if (next == 0) return;
        uint32 day = _day(e.slot) + 1;
        bytes32 old = authorized[day];
        if (old == 0) {
            authorized[day] = next;
            emit Authorized(day, next, e.blockRoot);
        } else if (old != next) {
            revert BadRoster();
        }
    }

    function _list(uint32 day, NativeRoster.Entry[] calldata supplied) private returns (NativeRoster.Day storage d) {
        d = rosters[day];
        bytes32 trusted = authorized[day];
        if (trusted == 0) revert BadRoster();
        if (d.root == 0) d.install(day, trusted, supplied);
        else if (supplied.length != 0 || d.root != trusted) revert BadRoster();
    }

    function _installWindow(uint64 epoch, LinkProofs.Base memory b) internal virtual {
        // Both profiles start the proposer window on their third day.
        if (epoch < (_slotMs() == 30000 ? 720 : 72)) return;
        for (uint64 i; i < 5; ++i) {
            uint64 e = epoch - 7 + i;
            uint8 size = b.size[i];
            uint32 bits = b.prior[i];
            bytes32 tag = keccak256(abi.encode(size, bits));
            if (observed[e] != 0) {
                if (observed[e] != tag) revert BadRoster();
                continue;
            }
            observed[e] = tag;
            if (size == 0) continue;
            NativeRoster.Day storage d = rosters[_day(e * 8)];
            if (d.root == 0 || size != (d.ids.length + 7) / 8 || bits >> d.ids.length != 0) revert BadRoster();
            for (uint256 j; j < d.ids.length; ++j) {
                if ((bits >> j) & 1 == 1) seen[e][d.ids[j]] = true;
            }
        }
    }

    function _vote(Work memory w, uint64 nowSlot, NativeRoster.Day storage d, bytes memory data, bytes calldata point)
        private
        view
        returns (bytes32)
    {
        if (data.length < 256) revert BadVote();
        // The vote's first eight bytes are its slot.
        // forge-lint: disable-next-line(unsafe-typecast)
        uint64 v = uint64(bytes8(data));
        if (v / 8 != w.epoch || v >= nowSlot || w.epoch < w.base.ffg.oldestEpoch) revert BadVote();
        uint32[] memory indices =
            d.committee(network, v, w.epoch == w.endorsedEpoch ? w.base.seed : w.base.previousSeed);
        bytes[] memory keys = new bytes[](indices.length);
        for (uint256 j; j < indices.length; ++j) {
            keys[j] = d.keys[d.ids[indices[j]]];
        }
        NativeEvidence.Vote memory vote = verifier.voteEvidence(data, point, network, d.root, keys);
        uint64 active;
        for (uint256 j; j < indices.length; ++j) {
            if (((vote.participants >> j) & 1) == 0) continue;
            uint32 i = indices[j];
            uint32 bit = uint32(1) << i;
            if ((w.seen & bit) != 0) continue;
            w.seen |= bit;
            if (d.active[i]) active += d.weights[i];
        }
        if (vote.target == w.target) {
            Ffg.count(w.base.ffg, nowSlot / 8, w.epoch, Ffg.Point(vote.sourceEpoch, vote.source), active);
        }
        return vote.digest;
    }

    function _signed(Work memory w, NativeEvidence.Frame calldata frame, uint64 next, NativeRoster.Day storage voters)
        private
        view
    {
        StateFields calldata s = frame.state;
        _fields(s, next);
        NativeRoster.Day storage actors = rosters[_day(next)];
        if (
            actors.root == 0 || actors.root != s.rosterRoot || actors.root != authorized[_day(next)]
                || s.height != w.height + 1
        ) {
            revert BadBlock();
        }
        bytes32 id = bytes32(frame.signedBlock[92:124]);
        actors.proposer(
            network,
            next,
            s.epoch == w.endorsedEpoch ? w.base.seed : w.base.nextSeed,
            id,
            seen,
            s.ruleVersion,
            w.base.ffg.oldestEpoch
        );
        bytes[] memory items;
        (w.tip, w.base.mix, items) = verifier.blockEvidence(frame, w.tip, w.base.mix, actors.keys[id]);
        bytes32[] memory digests = new bytes32[](items.length);
        for (uint256 i; i < items.length; ++i) {
            digests[i] = _vote(w, next, voters, items[i], frame.votePoints[i]);
            for (uint256 j; j < i; ++j) {
                if (digests[j] == digests[i]) revert BadVote();
            }
        }
        w.height = s.height;
        w.slot = next;
    }

    function _finish(Work memory w, NativeRoster.Day storage d, uint64 e, bytes32 root) internal virtual {
        Ffg.Weights memory totals = Ffg.Weights(d.w, d.x, d.f, true);
        uint64 weight = w.base.ffg.currentWeight;
        if (!Ffg.justified(weight, totals)) revert BadLink();
        Ffg.State memory n = Ffg.step(w.base.ffg, w.epoch, root, w.target, totals, totals);
        if (
            n.finalized.root != root || n.finalized.epoch != e || n.current.epoch != w.epoch
                || n.current.root != w.target
        ) {
            revert BadLink();
        }
        if (w.epoch == w.endorsedEpoch) emit Justified(w.epoch, w.target, weight, d.w, d.x, d.f);
        Ffg.retain(n, Ffg.retentionFloor(w.epoch + 1, 2, w.epoch + 1 < (_slotMs() == 30000 ? 720 : 72) ? 0 : 4));
        w.base.ffg = n;
    }

    function _parent(Point calldata p, FinalizedState memory e, NativeRoster.Day storage d)
        private
        view
        returns (Work memory w)
    {
        StateFields calldata f = p.state;
        if (f.nativeTime < T0) revert BadBlock();
        w.slot = (f.nativeTime - T0) / _slotMs();
        _fields(f, w.slot);
        w.epoch = e.epoch + 1;
        w.endorsedEpoch = e.epoch + 2;
        if (
            f.height <= e.height || f.height - e.height > 15 || f.epoch != w.epoch || f.rosterRoot != d.root
                || p.fieldsHash == 0
        ) {
            revert BadSequence();
        }
        w.height = f.height;
        w.tip = keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), StateV2.hash(f), p.fieldsHash));
    }

    function _initialVoteSet(LinkProofs.Base memory b, NativeRoster.Day storage d) private view {
        uint256 n = d.ids.length;
        if (b.seenSize != (n + 7) / 8 || b.seen >> n != 0) revert BadRoster();
        uint64 upper;
        for (uint256 j; j < n; ++j) {
            if (((b.seen >> j) & 1) == 1 && d.active[j]) upper += d.weights[j];
        }
        if (b.ffg.currentWeight > upper || b.ffg.previousWeight > d.x) revert BadVote();
        // P already records E as justified by the preceding current
        // target tally. Late votes can only increase its carried weight.
        // This consistency check cannot reconstruct that earlier tally.
        if (!Ffg.justified(b.ffg.previousWeight, Ffg.Weights(d.w, d.x, d.f, true))) revert BadVote();
    }

    function _endorse(Work memory w, Link calldata link, NativeRoster.Day storage d, FinalizedState memory e) private {
        w.seen = w.base.seen;
        w.target = w.base.target;
        _initialVoteSet(w.base, d);
        _installWindow(w.endorsedEpoch, w.base);
        _finish(w, d, e.epoch, e.blockRoot);
        // Reconstruct T including its signed parent link, allowing prior
        // epoch votes in T, and compare its exact realized Finality bytes.
        bytes32 parent = w.tip;
        _signed(w, link.suffix[0], w.endorsedEpoch * 8, d);
        if (uint64(bytes8(link.suffix[0].signedBlock[44:])) != w.endorsedEpoch * 8) revert BadBlock();
        openings.realized(w.tip, link.proofs[7], w.base.ffg);
        emit Realized(e.epoch, e.blockRoot, parent, w.tip);
        w.epoch = w.endorsedEpoch;
        w.target = w.tip;
        // T was the exact first slot. No voter of T's epoch could have
        // already been included, because votes must predate their block.
        w.seen = 0;
    }

    function _link(FinalizedState memory old, Link calldata link) internal returns (FinalizedState memory e) {
        e = _point(link.selected);
        uint32 day = _day(e.slot);
        if (
            e.epoch <= old.epoch || e.height <= old.height || day != _day(e.slot + 16) || link.suffix.length < 2
                || link.suffix.length > 9
        ) revert BadSequence();
        NativeRoster.Day storage d = _list(day, link.current);
        if (d.root != e.rosterRoot) revert BadRoster();
        Work memory w = _parent(link.parent, e, d);
        w.base = openings.base(old, e, link.selected.state, link.ancestry, w.tip, w.endorsedEpoch, link.proofs);
        _endorse(w, link, d, e);
        if (
            link.selected.state.nextRosterRoot != 0
                && (link.parent.state.nextRosterRoot != link.selected.state.nextRosterRoot
                    || link.suffix[0].state.nextRosterRoot != link.selected.state.nextRosterRoot)
        ) revert BadRoster();
        for (uint256 i = 1; i < link.suffix.length; ++i) {
            NativeEvidence.Frame calldata f = link.suffix[i];
            if (f.signedBlock.length < 422) revert BadBlock();
            uint64 next = uint64(bytes8(f.signedBlock[44:]));
            bool last = i + 1 == link.suffix.length;
            if (next <= w.slot || next / 8 != w.epoch + (last ? 1 : 0)) revert BadSequence();
            if (last) {
                // Every vote authenticating T must already have been
                // included under the independently authorized old roster.
                _finish(w, d, w.epoch - 1, w.base.target);
                _authorize(e, link.selected.state.nextRosterRoot);
                if (_day(next) != day) _list(day + 1, link.successor);
                else if (link.successor.length != 0) revert BadRoster();
            }
            _signed(w, f, next, d);
        }
        openings.realized(w.tip, link.proofs[8], w.base.ffg);
    }

    function advance(bytes calldata evidence) public virtual returns (FinalizedState memory result) {
        // Re-enter the ABI decoder only. Callers cannot use verify directly.
        (bool ok, bytes memory reply) = address(this).call(bytes.concat(this.verify.selector, evidence));
        if (!ok) assembly ("memory-safe") { revert(add(reply, 32), mload(reply)) }
        result = abi.decode(reply, (FinalizedState));
    }

    function verify(Link[] calldata links) external virtual returns (FinalizedState memory e) {
        if (block.chainid != _destination() || msg.sender != address(this) || links.length == 0 || links.length > 18) {
            revert BadSequence();
        }
        e = accepted;
        for (uint256 i; i < links.length; ++i) {
            e = _link(e, links[i]);
        }
        accepted = e;
        emit Advanced(e.blockRoot, e.height, e.stateRoot, e.nativeTimeMs);
    }
}
