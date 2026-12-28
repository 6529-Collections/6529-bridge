// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../src/StateV2.sol";
import {NativeFfg as Ffg} from "../../test/r19/native/NativeFfg.sol";
import {NativeHistory} from "../../test/r19/state/NativeHistory.sol";
import {IStateBridge, FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {TrialHistory} from "../../test/r19/shs/TrialHistory.sol";
import {TrialDuties} from "../../test/r19/shs/TrialDuties.sol";
import {BlsWindow} from "../../test/r19/shs/BlsWindow.sol";
import {ShsOpenings} from "../../test/r19/shs/ShsOpenings.sol";
import {ShsLink} from "../../test/r19/shs/ShsLink.sol";

interface WeightProof {
    function verify(bytes calldata proof, uint256[] calldata publicValues) external view returns (bool);
}

/// @notice One synthetic 02b transition from A264 to E296. No assets or production use.
/// @dev The AIR proves three native strict weight tests over authenticated participants.
/// Solidity still verifies the selected signatures, ancestry, eligibility, roots, duties,
/// first inclusions, finality records and the order of the two epoch transitions.
/// The registered bootstrap, deployed contracts and generated verifier must be pinned
/// independently. The caller does not select a verifier or supply public values.
contract QuorumLink is IStateBridge {
    error BadSetup();
    error WrongStep();
    error WrongBranch();
    error WrongRecord();
    error WrongVoter();
    error WrongProof();

    event Endorsed(bytes32 indexed selected, bytes32 indexed target, uint64 support, uint64 endorsing);
    event Proven(bytes32 indexed program, bytes32 indexed statement, bytes32 proofDigest);

    uint32 private constant DAY = 20747;
    bytes32 private constant PLAN = 0xb9891ee461c245c3ba9fbdef314d033cfae84022c4b6dc14bc67c6f7bdcd87c9;
    bytes32 private constant AUTH = 0x655e27ed2fd4c153c699db0d2d9c859a2e1d9ebdb006557b6d13fd61e40507b7;
    bytes32 private constant HEAD = 0x33f63820141d0da556b2e48a998e04753891f7349d562844e3ca3c71588c1a1c;
    uint32 private constant VERSION = 4;
    // Pinned generated runtime hashes under the exact standalone Solidity
    // settings. Both sizes encode the same 17-input application statement.
    bytes32 private constant ROWS_64 = 0x7a6680374afe150b5b2ef9bb2916b1bfaa9e298ef29846d3169de50b8c3df320;
    bytes32 private constant ROWS_1024 = 0x3c9c0b1cfe1247f682170a2cffda6b58ba67618a18969eb3b5270c3d9207d416;

    TrialDuties public immutable duties;
    BlsWindow public immutable prefix;
    ShsOpenings public immutable openings;
    WeightProof public immutable verifier;
    bytes32 public immutable program;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    bytes32 public immutable roster;
    bytes32 public immutable schedule;
    bytes32 public immutable manifest;
    FinalizedState private accepted;

    constructor(TrialDuties d, Wire.Prior memory initial, WeightProof v, bytes32 expectedCodeHash) {
        BlsWindow window = d.prefix();
        (bytes32 anchor, uint64 epoch, uint64 slot, uint64 height, uint32 rule,) = window.latest();
        if (
            block.chainid != 31337 || window.plan() != PLAN || window.head() != HEAD || anchor != AUTH
                || window.grantPin() != 0 || window.height() != 287 || window.slot() != 287 || epoch != 33
                || slot != 264 || height != 264 || rule != 1 || window.ids(DAY).length != 6
                || window.authorized(DAY) != d.roster() || Wire.blockRoot(initial.state, initial.fieldsHash) != anchor
                || address(v).code.length == 0 || address(v).codehash != expectedCodeHash
                || (expectedCodeHash != ROWS_64 && expectedCodeHash != ROWS_1024)
        ) revert BadSetup();
        prefix = window;
        duties = d;
        openings = new ShsOpenings();
        verifier = v;
        program = expectedCodeHash;
        network = d.network();
        roster = d.roster();
        schedule = window.schedule(1);
        manifest = d.manifest();
        bootstrap = keccak256(
            abi.encode(keccak256("6529.LocalQuorumLink.v1"), PLAN, anchor, HEAD, d.manifest(), expectedCodeHash)
        );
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
            VERSION
        );
    }

    function _fields(StateFields calldata f, uint64 slot) private view {
        if (
            f.height != slot || f.epoch != slot / 8 || f.networkId != network
                || f.nativeTime != 20746 * 86400000 + slot * 300000 || f.ruleVersion != 2
                || f.ruleScheduleRoot != schedule || f.rosterRoot != roster || f.nextRosterHeight != 0
                || f.nextRosterRoot != 0
        ) revert WrongStep();
    }

    function _point(Wire.Prior calldata row, uint64 slot) private view returns (FinalizedState memory) {
        _fields(row.state, slot);
        if (row.fieldsHash == 0) revert WrongBranch();
        return _record(row.state, Wire.blockRoot(row.state, row.fieldsHash));
    }

    function _ancestor(
        bytes32 root,
        uint64 height,
        FinalizedState memory end,
        StateFields calldata fields,
        bytes calldata path
    ) private view {
        FinalizedState memory a;
        a.network = network;
        a.height = height;
        a.blockRoot = root;
        if (root == 0 || !NativeHistory.verify(a, end, fields, path)) revert WrongBranch();
    }

    function _start(ShsLink.Link calldata link, FinalizedState memory selected, uint256[] memory inputs)
        private
        view
        returns (ShsLink.Work memory w)
    {
        FinalizedState memory p = _point(link.parent, 311);
        _ancestor(accepted.blockRoot, 264, selected, link.selected.state, link.paths[0]);
        _ancestor(HEAD, 287, selected, link.selected.state, link.paths[1]);
        _ancestor(selected.blockRoot, 296, p, link.parent.state, link.paths[2]);
        _ancestor(link.middle, 304, p, link.parent.state, link.paths[3]);
        ShsOpenings.Base memory opened = openings.base(p.blockRoot, 37, link.proofs);
        Ffg.State memory s = opened.ffg;
        if (
            s.current.epoch != 37 || s.current.root != selected.blockRoot || s.finalized.epoch >= 37
                || s.oldestEpoch != 37 || (s.bits & 1) == 0
        ) revert WrongRecord();
        w.totals = prefix.weights(DAY);
        if (!w.totals.present) revert WrongRecord();
        for (uint32 i; i < 6; ++i) {
            inputs[i] = prefix.activeWeight(DAY, i);
            if (inputs[i] == 0) revert WrongVoter();
        }
        inputs[6] = w.totals.w;
        inputs[7] = w.totals.x;
        inputs[8] = w.totals.f;
        inputs[9] = opened.prior;
        inputs[10] = opened.seen;
        inputs[13] = s.previousWeight;
        inputs[14] = s.currentWeight;
        w.history = TrialHistory.open(p.height, link.parent.state.txHistoryAcc, link.peaks);
        w.head = p.blockRoot;
        w.ffg = s;
        w.target = link.middle;
        w.seen = opened.seen;
        w.mix = opened.mix;
        w.seed = opened.previousSeed;
        w.nextSeed = opened.seed;
    }

    /// This path exists only when both native thresholds pass and the current
    /// checkpoint is the immediately preceding justified one. In that case the
    /// fourth rule of NativeFfg.step always matches last. Verify the thresholds
    /// against the reconstructed inputs before publishing anything.
    function _boundary(ShsLink.Work memory w, uint64 slot) private pure {
        uint64 epoch = slot / 8 - 1;
        Ffg.State memory s = w.ffg;
        if (s.current.epoch + 1 != epoch || (s.bits & 1) != 1) revert WrongRecord();
        Ffg.State memory n;
        n.previous = Ffg.copyPoint(s.current);
        n.finalized = Ffg.copyPoint(s.current);
        n.current = Ffg.Point(epoch, w.target);
        n.bits = ((s.bits << 1) & 15) | 3;
        n.previousWeight = s.currentWeight;
        n.oldestEpoch = s.oldestEpoch;
        Ffg.retain(n, Ffg.retentionFloor(epoch + 1, 2, 0));
        w.ffg = n;
    }

    function _include(ShsLink.Work memory w, Wire.Frame calldata f, Wire.Context memory c) private view {
        if (f.voter >= 6) revert WrongVoter();
        uint32 bit = uint32(1) << f.voter;
        if (w.seen & bit != 0) revert WrongVoter();
        uint64 slot = f.state.height;
        (, uint64 weight) =
            duties.checkVote(slot - 1, slot, f.voter, w.seed, c.parent, c.source.epoch, c.source.root, c.target, f.vote);
        if (!Ffg.count(w.ffg, slot / 8, (slot - 1) / 8, c.source, weight)) revert WrongVoter();
        w.seen |= bit;
    }

    function _one(ShsLink.Work memory w, Wire.Frame calldata f, uint64 slot) private view {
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
        if (boundary) _boundary(w, slot);
        if (f.vote.length != 0) _include(w, f, c);
        bytes memory context = Wire.context(f.state, c);
        if (TrialHistory.append(w.history, c.parent, context) != f.state.txHistoryAcc) revert WrongBranch();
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

    function verify(ShsLink.Link calldata link, bytes calldata proof)
        external
        view
        returns (ShsLink.Outcome memory out, bytes32 statement, bytes32 proofDigest)
    {
        if (msg.sender != address(this) || link.suffix.length != 9 || link.suffix[0].vote.length != 0) {
            revert WrongStep();
        }
        if (keccak256(msg.data[4:]) != keccak256(abi.encode(link, proof))) revert WrongStep();
        uint256[] memory inputs = new uint256[](17);
        out.result = _point(link.selected, 296);
        ShsLink.Work memory w = _start(link, out.result, inputs);
        out.support = w.ffg.currentWeight;
        for (uint64 i; i < 9; ++i) {
            Wire.Frame calldata f = link.suffix[i];
            if (i == 8) {
                inputs[11] = w.seen;
                inputs[15] = w.ffg.currentWeight;
                out.endorsing = w.ffg.currentWeight;
            }
            _one(w, f, 312 + i);
            if (i == 0) out.endorsed = w.head;
            if (i == 8 && f.vote.length != 0) inputs[12] = uint32(1) << f.voter;
        }
        inputs[16] = w.ffg.previousWeight;
        for (uint256 i; i < inputs.length; ++i) {
            if (inputs[i] > type(uint32).max) revert WrongProof();
        }
        if (address(verifier).codehash != program || !verifier.verify(proof, inputs)) revert WrongProof();
        return (out, keccak256(abi.encode(inputs)), keccak256(proof));
    }

    function advance(bytes calldata evidence) external returns (FinalizedState memory result) {
        if (block.chainid != 31337 || accepted.blockRoot != AUTH || evidence.length > 262144) revert WrongStep();
        (bool ok, bytes memory reply) = address(this).staticcall(bytes.concat(this.verify.selector, evidence));
        if (!ok) assembly ("memory-safe") { revert(add(reply, 32), mload(reply)) }
        (ShsLink.Outcome memory out, bytes32 statement, bytes32 proofDigest) =
            abi.decode(reply, (ShsLink.Outcome, bytes32, bytes32));
        result = out.result;
        accepted = result;
        emit Proven(program, statement, proofDigest);
        emit Endorsed(result.blockRoot, out.endorsed, out.support, out.endorsing);
        emit Advanced(result.blockRoot, result.height, result.stateRoot, result.nativeTimeMs);
    }
}
