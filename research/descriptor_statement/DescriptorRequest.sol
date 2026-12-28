// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../src/StateV2.sol";
import {NativeFfg as Ffg} from "../../test/r19/native/NativeFfg.sol";
import {NativeHistory} from "../../test/r19/state/NativeHistory.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {TrialHistory} from "../../test/r19/shs/TrialHistory.sol";
import {BlsWindow} from "../../test/r19/shs/BlsWindow.sol";
import {ThousandOpenings} from "../thousand_link/ThousandOpenings.sol";
import {ThousandDuties} from "../thousand_roles/ThousandDuties.sol";
import {DescriptorBody as Body} from "./DescriptorBody.sol";

interface IFrameKeys {
    struct Context {
        uint64 slot;
        uint32 proposer;
        bytes32 proposalSeed;
        bytes32 voteSeed;
        bytes32 root;
        bytes32 parent;
        uint64 sourceEpoch;
        bytes32 source;
        bytes32 target;
    }

    function duties() external view returns (address);
    function count() external view returns (uint32);
    function openingHead(uint32 proposer) external view returns (bytes32);
    function frame(Context calldata c, uint32[] calldata voters) external view returns (bytes32, uint64);
}

/// Cost and interoperability experiment. Produces an expected public input ONLY.
/// All later headers, votes, signature commitments and outputs remain unverified
/// without the entire proof for the corresponding fixed program. No publication,
/// signed assertion, award or IStateBridge endpoint is provided.
contract DescriptorRequest {
    error BadStart();
    error BadSequence();
    error BadProof();
    error BadFinality();
    error BadReveal();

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
        uint64 endorsing;
        Body.Row[9] rows;
    }

    BlsWindow public immutable prefix;
    ThousandOpenings public immutable openings;
    IFrameKeys public immutable keys;
    bytes32 public immutable anchor;
    bytes32 public immutable network;
    bytes32 public immutable roster;
    bytes32 public immutable schedule;
    bytes32 public immutable manifest;
    bytes32 public immutable bootstrap;
    uint32 public immutable count;

    // Anyone can continue an exact request. Partial work on different
    // openings, inputs or proposal commitments cannot displace another request.
    mapping(bytes32 => bool) public prepared;

    event Pending(bytes32 indexed id, uint64 height, bytes32 head);
    event Requested(bytes32 indexed digest, bytes32 indexed id);

    constructor(IFrameKeys k, ThousandOpenings o, bytes32 pin) {
        ThousandDuties d = ThousandDuties(k.duties());
        BlsWindow a = d.prefix();
        uint32 n = k.count();
        (bytes32 opened, uint256 members,,,) = a.roster(20747);
        (bytes32 atRoot, uint64 epoch, uint64 atSlot, uint64 height, uint32 rule,) = a.latest();
        bytes32 actual = keccak256(
            abi.encode(
                keccak256("6529.DescriptorRequest.v1"),
                a.plan(),
                d.manifest(),
                n,
                address(a).codehash,
                address(d).codehash,
                address(k).codehash,
                address(o).codehash
            )
        );
        if (
            block.chainid != 31337 || pin != actual || (n != 1000 && n != 2000 && n != 4096) || opened == 0
                || n != members || opened != d.roster() || a.authorized(20747) != opened || a.height() != 287
                || a.slot() != 287 || a.head() == 0 || atRoot == 0 || atRoot != d.authority() || atSlot != 264
                || height != 264 || epoch != 33 || rule != 1 || d.configPin() != a.configPin() || a.grantPin() != 0
                || d.manifest() == 0 || d.opened() != (n + 99) / 100 || address(o).code.length == 0
        ) revert BadStart();
        prefix = a;
        openings = o;
        keys = k;
        anchor = atRoot;
        network = d.network();
        roster = opened;
        schedule = a.schedule(1);
        manifest = d.manifest();
        count = n;
        bootstrap = actual;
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
            0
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
        _ancestor(anchor, 264, w.selected, link.selected.state, link.paths[0]);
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

    function _reveal(Body.Frame calldata f, bytes32 previous) private view returns (bytes32) {
        if (f.opening == 0) revert BadReveal();
        bytes32 chained = f.opening;
        for (uint64 e = 288 / 8; e <= f.state.height / 8; ++e) {
            chained = keccak256(abi.encodePacked(chained));
        }
        if (chained != keys.openingHead(f.proposer)) revert BadReveal();
        return
            keccak256(abi.encode(keccak256("6529.ChainRandaoMix.v1"), previous, keccak256(abi.encodePacked(f.opening))));
    }

    function _apply(Work memory w, Body.Frame calldata f) private view {
        uint64 slot = w.history.height + 1;
        if (slot < 312 || slot > 320 || w.head == 0 || w.seen.length != count / 8) revert BadSequence();
        _fields(f.state, slot);
        bool boundary = slot % 8 == 0;
        bytes32 seed = boundary ? w.nextSeed : w.seed;
        Wire.Context memory c;
        c.parent = w.head;
        c.proposerId = prefix.proposerAt(slot, seed, f.proposer);
        c.mix = _reveal(f, w.mix);
        c.manifest = manifest;
        c.source = Ffg.copyPoint(w.ffg.current);
        c.target = w.target;

        // Use the old source and committee for the prior slot's votes.
        // The boundary transition sees none of this block's votes.
        uint64 early;
        if (boundary) early = _boundary(w, slot);
        (bytes32 head, bytes32 bind, bytes memory context) = Body.build(f, c, w.seen);
        if (head == 0 || TrialHistory.append(w.history, w.head, context) != f.state.txHistoryAcc) revert BadProof();
        IFrameKeys.Context memory query =
            IFrameKeys.Context(slot, f.proposer, seed, w.seed, head, w.head, c.source.epoch, c.source.root, c.target);
        (bytes32 indexedInputs, uint64 weight) = keys.frame(query, f.voters);
        if (weight == 0 || !Ffg.count(w.ffg, slot / 8, (slot - 1) / 8, c.source, weight)) revert BadFinality();
        openings.realized(head, f.finality, w.ffg);
        w.rows[slot - 312] =
            Body.Row(slot, uint32(f.voters.length + 1), bind, f.descriptor, f.proposalHash, indexedInputs);
        if (slot == 312) {
            w.support = early;
            w.target = head;
            w.seed = seed;
            w.nextSeed = w.mix;
            w.seen = new bytes(count / 8);
        } else if (slot == 320) {
            w.endorsing = early;
        }
        w.head = head;
        w.mix = c.mix;
    }

    function _save(Work memory w) private returns (bytes memory encoded) {
        encoded = abi.encode(w);
        bytes32 id = keccak256(encoded);
        if (prepared[id]) revert BadSequence();
        prepared[id] = true;
        emit Pending(id, w.history.height, w.head);
    }

    function begin(Meta calldata link) external returns (bytes memory) {
        if (block.chainid != 31337 || msg.data.length > 125000) revert BadSequence();
        return _save(_open(link));
    }

    function _digest(Body.Row[9] memory rows) internal view virtual returns (bytes32) {
        return Body.digest(rows);
    }

    /// The caller can replay the public inputs to reconstruct the exact
    /// untrusted intermediate bytes. Every accepted continuation must hash
    /// to a result previously produced by this specific contract.
    function extend(bytes calldata previous, Body.Frame[] calldata frames)
        external
        returns (bytes memory work, bytes32 requested)
    {
        if (
            block.chainid != 31337 || msg.data.length > 125000 || !prepared[keccak256(previous)] || frames.length == 0
                || frames.length > 9
        ) revert BadSequence();
        Work memory w = abi.decode(previous, (Work));
        for (uint256 i; i < frames.length; ++i) {
            _apply(w, frames[i]);
        }
        work = _save(w);
        if (w.history.height == 320) {
            requested = _digest(w.rows);
            emit Requested(requested, keccak256(work));
        }
    }
}
