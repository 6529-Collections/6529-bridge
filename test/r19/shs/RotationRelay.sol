// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {IStateBridge, FinalizedState} from "../state/IStateBridge.sol";
import {BlsWindow} from "./BlsWindow.sol";
import {NativeShs} from "./NativeShs.sol";
import {RotationDuties} from "./RotationDuties.sol";
import {RotationRoster} from "./RotationRoster.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";
import {TrialHistory} from "./TrialHistory.sol";

/// Rule 2 pruned below epoch 70. The first complete Rule 3 window
/// spans [70,73] at epoch 77. Resolve votes by key ID in the new list.
library RotationParticipation {
    function mask(
        mapping(uint64 => mapping(bytes32 => bool)) storage seen,
        bytes32[] memory ids,
        uint64 epoch,
        uint64 oldest
    ) internal view returns (uint32 eligible) {
        if (epoch < 72 || epoch - 7 < oldest) return 0;
        for (uint32 i; i < ids.length; ++i) {
            for (uint64 e = epoch - 7; e <= epoch - 4; ++e) {
                if (seen[e][ids[i]]) {
                    eligible |= uint32(1) << i;
                    break;
                }
            }
        }
    }
}

/// @notice Local reference for the gapless, idle SHS trial through slot 616.
/// @dev Both enrollments require a finalized old-day registration. This
/// projection checks the native duties, finality and history on one branch.
/// It assumes the synthetic state transitions and does no fork selection.
contract RotationRelay is IStateBridge {
    error BadStart();
    error WrongHandover();
    error WrongSuccessor();
    error BadVote();
    error DifferentFinality();
    error NoAdvance();

    uint32 private constant FIRST = 20747;
    uint32 private constant SECOND = 20748;
    uint64 private constant T0 = 20746 * 86400000;

    BlsWindow public immutable prefix;
    RotationDuties public immutable duties;
    RotationRoster public immutable lists;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    bytes32 public head;
    uint64 public height;
    bytes32 public mix;
    bytes32 public announced;
    mapping(uint64 => bytes32) public seeds;
    mapping(uint64 => uint256) public participation;
    mapping(uint64 => mapping(bytes32 => bool)) public seen;
    mapping(uint64 => uint32) public proposerMask;
    mapping(uint64 => FinalizedState) private targets;
    Ffg.State private state;
    TrialHistory.Frontier private history;

    event Observed(uint64 indexed slot, bytes32 indexed root, bytes32 mix, bytes32 historyRoot);
    event FirstVote(uint64 indexed duty, uint32 indexed voter, uint64 weight, bytes32 target);
    event Realized(uint64 indexed atSlot, uint64 indexed epoch, bytes32 root);

    constructor(
        BlsWindow w,
        NativeShs v,
        RotationRoster cache,
        bytes32 pin,
        Wire.Prior[4] memory prior,
        bytes32[] memory peaks
    ) {
        if (
            block.chainid != 31337 || w.height() != 287 || w.slot() != 287 || w.grantPin() != 0
                || pin != keccak256(abi.encode(keccak256("6529.RotationReplay.v1"), w.plan()))
        ) revert BadStart();
        prefix = w;
        lists = cache;
        network = w.network();
        bootstrap = pin;
        head = w.head();
        height = 287;
        state = w.finality();
        for (uint64 i; i < 3; ++i) {
            (bytes32 root, uint64 slot, uint64 h,) = w.targets(33 + i);
            StateFields memory f = prior[i].state;
            if (
                slot != (33 + i) * 8 || slot != h || f.height != h || f.epoch != 33 + i || f.networkId != network
                    || f.ruleVersion != 1 || Wire.blockRoot(f, prior[i].fieldsHash) != root
            ) revert BadStart();
            _record(f, root);
        }
        if (
            state.finalized.epoch != 33 || state.finalized.root == 0 || targets[33].blockRoot != state.finalized.root
                || prior[3].state.height != 287 || Wire.blockRoot(prior[3].state, prior[3].fieldsHash) != head
        ) revert BadStart();
        history = TrialHistory.openAt(287, prior[3].state.txHistoryAcc, peaks);
        seeds[36] = w.initialSeed(36);
        seeds[37] = w.initialSeed(37);
        mix = w.mix();
        duties = new RotationDuties(w, v, cache);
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
            4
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

    /// The caller supplies openings only. The authenticated branch selects
    /// the fixing checkpoint, its roster commitment and the activation parent.
    function install(RotationDuties.Setup calldata setup) external {
        FinalizedState memory fix = latest();
        uint32 day = setup.grants.day;
        if (height == 287) {
            if (day != FIRST || fix.height != 264 || fix.rule != 1) revert WrongHandover();
        } else if (height == 575) {
            if (day != SECOND || fix.height != 552 || fix.rule != 2 || announced != setup.grants.rosterRoot) {
                revert WrongHandover();
            }
        } else {
            revert WrongHandover();
        }
        if (duties.roster(day) != 0) revert WrongHandover();
        duties.install(fix.blockRoot, head, setup);
    }

    function _weights(uint64 epoch) private view returns (Ffg.Weights memory) {
        if (epoch < 36) return prefix.weights(20746);
        return lists.weights(duties.roster(epoch < 72 ? FIRST : SECOND));
    }

    function _enter(uint64 epoch, Ffg.State memory s) private returns (Ffg.State memory n) {
        bytes32 previous = targets[epoch - 2].blockRoot;
        bytes32 current = targets[epoch - 1].blockRoot;
        if (previous == 0 || current == 0) revert WrongSuccessor();
        n = Ffg.step(s, epoch - 1, previous, current, _weights(epoch - 2), _weights(epoch - 1));
        Ffg.retain(n, Ffg.retentionFloor(epoch, 2, epoch < 72 ? 0 : 4));
        Ffg.Point memory p = n.finalized;
        if (p.epoch < s.finalized.epoch || p.root == 0 || targets[p.epoch].blockRoot != p.root) {
            revert DifferentFinality();
        }
        if (p.epoch > s.finalized.epoch) emit Realized(epoch * 8, p.epoch, p.root);
    }

    function _vote(Wire.Frame memory f, Wire.Context memory c, Ffg.State memory s, bytes32 roster) private {
        uint64 duty = f.state.height - 1;
        uint64 epoch = duty / 8;
        if (duty < 288 || c.target == 0) revert BadVote();
        bytes32[] memory ids = lists.ids(roster);
        if (f.voter >= ids.length || seen[epoch][ids[f.voter]]) revert BadVote();
        (, uint64 weight) = duties.checkVote(
            duty, f.state.height, f.voter, seeds[epoch], c.parent, c.source.epoch, c.source.root, c.target, f.vote
        );
        seen[epoch][ids[f.voter]] = true;
        participation[epoch] |= uint256(1) << f.voter;
        if (!Ffg.count(s, f.state.epoch, epoch, c.source, weight)) revert BadVote();
        emit FirstVote(duty, f.voter, weight, c.target);
    }

    function _checkDay(StateFields memory f) private returns (uint32 day) {
        uint64 slot = f.height;
        day = slot < 576 ? FIRST : SECOND;
        if (
            slot != height + 1 || slot > 616 || f.networkId != network || f.epoch != slot / 8
                || f.nativeTime != T0 + slot * 300000 || f.ruleVersion != (slot < 576 ? 2 : 3)
                || f.ruleScheduleRoot != prefix.schedule(f.ruleVersion - 1)
        ) revert WrongSuccessor();
        if (f.rosterRoot == 0 || f.rosterRoot != duties.roster(day)) revert WrongHandover();
        if (slot >= 552 && slot < 576) {
            if (f.nextRosterHeight != 576 || f.nextRosterRoot == 0) revert WrongHandover();
            if (slot == 552) announced = f.nextRosterRoot;
            else if (announced != f.nextRosterRoot) revert WrongHandover();
        } else if (f.nextRosterHeight != 0 || f.nextRosterRoot != 0) {
            revert WrongHandover();
        }
    }

    /// Calldata adapter for the canonical StateProof decoder.
    function checkRecord(bytes32 root, bytes calldata proof, bytes32 expected) external pure {
        if (keccak256(StateProof.verify(root, hex"0c1a", proof)) != expected) revert DifferentFinality();
    }

    function _one(Wire.Frame memory f, Ffg.State memory s, TrialHistory.Frontier memory frontier)
        private
        returns (Ffg.State memory)
    {
        StateFields memory data = f.state;
        uint32 day = _checkDay(data);
        uint64 slot = data.height;
        uint64 epoch = data.epoch;
        Wire.Context memory c;
        c.parent = head;
        c.manifest = duties.manifest(day);
        // The signed source and target precede the boundary. Process the
        // completed epoch before crediting any vote in the new block.
        c.source = Ffg.copyPoint(s.current);
        c.target = targets[(slot - 1) / 8].blockRoot;
        if (slot % 8 == 0) {
            s = _enter(epoch, s);
            if (epoch >= 72) {
                proposerMask[epoch] = RotationParticipation.mask(seen, lists.ids(data.rosterRoot), epoch, s.oldestEpoch);
            }
        }
        c.proposerId = lists.proposerAt(data.rosterRoot, network, slot, seeds[epoch], f.proposer, proposerMask[epoch]);
        c.mix = duties.revealed(slot, f.proposer, f.opening, mix, f.randao);
        bytes32 dutyRoster = slot == 576 ? duties.roster(FIRST) : data.rosterRoot;
        if (f.vote.length != 0) _vote(f, c, s, dutyRoster);
        bytes memory ctx = Wire.contextAt(data, c);
        if (TrialHistory.appendAt(frontier, head, ctx) != data.txHistoryAcc) revert WrongSuccessor();
        bytes32 root = Wire.rootAt(f, c, ctx, dutyRoster);
        duties.checkProposal(slot, f.proposer, root, f.proposal);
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
