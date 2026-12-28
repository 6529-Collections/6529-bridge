// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {IStateBridge, FinalizedState} from "../state/IStateBridge.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";
import {TrialHistory} from "./TrialHistory.sol";
import {TrialDuties} from "./TrialDuties.sol";
import {BlsWindow} from "./BlsWindow.sol";

/// @notice A local differential reference for one native SHS projection.
/// @dev Replays a linear signed trial. Source execution, enrollment and fork
/// choice are experimental assumptions. This expensive path provides a check
/// on direct checkpoint proofs. There is no operator or checkpoint signer.
contract ShsRelay is IStateBridge {
    error BadStart();
    error WrongSuccessor();
    error BadVote();
    error DifferentFinality();
    error NoAdvance();

    TrialDuties public immutable duties;
    BlsWindow public immutable prefix;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    bytes32 public immutable manifest;
    bytes32 public immutable roster;
    bytes32 public immutable schedule;
    uint64 public height;
    bytes32 public head;
    bytes32 public mix;
    mapping(uint64 => bytes32) public seeds;
    mapping(uint64 => uint256) public participation;
    mapping(uint64 => FinalizedState) private targets;

    Ffg.State private state;
    TrialHistory.Frontier private history;

    event Observed(uint64 indexed slot, bytes32 indexed root, bytes32 mix, bytes32 historyRoot);
    event FirstVote(uint64 indexed duty, uint32 indexed voter, uint64 weight, bytes32 target);
    event Realized(uint64 indexed atSlot, uint64 indexed epoch, bytes32 root);

    constructor(TrialDuties d, bytes32 pin, Wire.Prior[4] memory prior, bytes32[] memory peaks) {
        BlsWindow w = d.prefix();
        bytes32 expected = keccak256(abi.encode(keccak256("6529.ShsReplay.v1"), w.plan(), d.manifest()));
        if (block.chainid != 31337 || w.height() != 287 || w.slot() != 287 || expected != pin) revert BadStart();
        duties = d;
        prefix = w;
        network = d.network();
        manifest = d.manifest();
        bootstrap = pin;
        roster = d.roster();
        schedule = w.schedule(1);
        head = w.head();
        height = 287;
        state = w.finality();
        if (state.finalized.epoch != 33 || state.finalized.root == 0) revert BadStart();
        for (uint64 i; i < 3; ++i) {
            (bytes32 root, uint64 atSlot, uint64 atHeight,) = w.targets(33 + i);
            StateFields memory f = prior[i].state;
            if (
                atSlot != (33 + i) * 8 || atSlot != atHeight || f.height != atHeight || f.epoch != 33 + i
                    || f.networkId != network || f.ruleVersion != 1 || Wire.blockRoot(f, prior[i].fieldsHash) != root
            ) {
                revert BadStart();
            }
            _record(f, root);
        }
        if (
            targets[33].blockRoot != state.finalized.root || prior[3].state.height != 287
                || Wire.blockRoot(prior[3].state, prior[3].fieldsHash) != head
        ) revert BadStart();
        history = TrialHistory.open(287, prior[3].state.txHistoryAcc, peaks);
        seeds[36] = w.initialSeed(36);
        seeds[37] = w.initialSeed(37);
        mix = w.mix();
    }

    function _record(StateFields memory f, bytes32 root) private {
        targets[f.epoch] = FinalizedState(
            network,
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
            2
        );
    }

    function latest() public view returns (FinalizedState memory result) {
        result = targets[state.finalized.epoch];
        if (block.chainid != 31337 || result.blockRoot == 0 || result.blockRoot != state.finalized.root) {
            revert DifferentFinality();
        }
    }

    function finality() external view returns (Ffg.State memory) {
        return state;
    }

    // Calldata adapter for the canonical StateProof decoder. This helper
    // supplies no evidence that its argument is a trusted root.
    function checkRecord(bytes32 root, bytes calldata proof, bytes32 expected) external pure {
        if (keccak256(StateProof.verify(root, hex"0c1a", proof)) != expected) revert DifferentFinality();
    }

    /// Exposes the exact projected header calculation for differential checks.
    function nativeRoot(Wire.Frame calldata f, Wire.Context calldata c) external pure returns (bytes32) {
        return Wire.root(f, c, Wire.context(f.state, c));
    }

    function _weights(uint64 epoch) private view returns (Ffg.Weights memory) {
        return prefix.weights(epoch < 36 ? 20746 : 20747);
    }

    function _enter(uint64 epoch, Ffg.State memory s) private returns (Ffg.State memory n) {
        bytes32 previous = targets[epoch - 2].blockRoot;
        bytes32 current = targets[epoch - 1].blockRoot;
        if (previous == 0 || current == 0) revert WrongSuccessor();
        n = Ffg.step(s, epoch - 1, previous, current, _weights(epoch - 2), _weights(epoch - 1));
        Ffg.retain(n, Ffg.retentionFloor(epoch, 2, 0));
        Ffg.Point memory p = n.finalized;
        if (p.epoch < s.finalized.epoch || p.root == 0 || targets[p.epoch].blockRoot != p.root) {
            revert DifferentFinality();
        }
        if (p.epoch > s.finalized.epoch) emit Realized(epoch * 8, p.epoch, p.root);
    }

    function _vote(Wire.Frame memory f, Wire.Context memory c, Ffg.State memory s) private {
        uint64 duty = f.state.height - 1;
        uint64 epoch = duty / 8;
        if (duty < 288 || f.voter >= 256 || c.target == 0) revert BadVote();
        uint256 bit = uint256(1) << f.voter;
        if (participation[epoch] & bit != 0) revert BadVote();
        (, uint64 weight) = duties.checkVote(
            duty, f.state.height, f.voter, seeds[epoch], c.parent, c.source.epoch, c.source.root, c.target, f.vote
        );
        participation[epoch] |= bit;
        if (!Ffg.count(s, f.state.epoch, epoch, c.source, weight)) revert BadVote();
        emit FirstVote(duty, f.voter, weight, c.target);
    }

    function _context(Wire.Frame memory f, Ffg.State memory s) private view returns (Wire.Context memory c) {
        uint64 atSlot = f.state.height;
        c.parent = head;
        c.proposerId = prefix.proposerAt(atSlot, seeds[f.state.epoch], f.proposer);
        c.mix = duties.revealed(atSlot, f.proposer, f.opening, mix, f.randao);
        c.manifest = manifest;
        c.source = Ffg.copyPoint(s.current);
        c.target = targets[(atSlot - 1) / 8].blockRoot;
    }

    function _one(Wire.Frame memory f, Ffg.State memory s, TrialHistory.Frontier memory frontier)
        private
        returns (Ffg.State memory)
    {
        StateFields memory data = f.state;
        uint64 slot = data.height;
        uint64 epoch = slot / 8;
        if (
            slot != height + 1 || slot >= 352 || data.epoch != epoch || data.networkId != network
                || data.nativeTime != 20746 * 86400000 + slot * 300000 || data.ruleVersion != 2
                || data.rosterRoot != roster || data.ruleScheduleRoot != schedule || data.nextRosterHeight != 0
                || data.nextRosterRoot != 0
        ) revert WrongSuccessor();

        Wire.Context memory c = _context(f, s);
        // A vote at a boundary signed the prior slot's source and target.
        // Complete the old epoch before crediting this inclusion.
        if (slot % 8 == 0) s = _enter(epoch, s);
        if (f.vote.length != 0) _vote(f, c, s);
        bytes memory ctx = Wire.context(data, c);
        if (TrialHistory.append(frontier, head, ctx) != data.txHistoryAcc) revert WrongSuccessor();
        bytes32 root = this.nativeRoot(f, c);
        duties.checkProposal(slot, seeds[epoch], f.proposer, root, f.proposal);
        this.checkRecord(root, f.finality, keccak256(Ffg.encode(s)));
        if (slot % 8 == 0) _record(data, root);
        if (slot % 8 == 7) seeds[epoch + 2] = c.mix;
        head = root;
        height = slot;
        mix = c.mix;
        emit Observed(slot, root, mix, data.txHistoryAcc);
        return s;
    }

    function advance(bytes calldata evidence) external returns (FinalizedState memory result) {
        if (block.chainid != 31337 || evidence.length > 131072) revert WrongSuccessor();
        Wire.Frame[] memory frames = abi.decode(evidence, (Wire.Frame[]));
        if (frames.length == 0 || frames.length > 16 || keccak256(evidence) != keccak256(abi.encode(frames))) {
            revert WrongSuccessor();
        }
        Ffg.State memory s = state;
        TrialHistory.Frontier memory frontier = history;
        for (uint256 i; i < frames.length; ++i) {
            s = _one(frames[i], s, frontier);
        }
        if (s.finalized.epoch <= state.finalized.epoch) revert NoAdvance();
        history = frontier;
        state = s;
        result = latest();
        emit Advanced(result.blockRoot, result.height, result.stateRoot, result.nativeTimeMs);
    }
}
