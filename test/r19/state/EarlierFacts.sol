// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState, IStateBridge} from "./IStateBridge.sol";
import {NativeHistory} from "./NativeHistory.sol";
import {StateFields} from "../../../src/StateV2.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";

/// @notice Read an earlier finalized checkpoint A from a verified end state E.
/// E must either carry the Finality record directly, or commit to an ancestor B
/// that carries it. Inclusion of B alone never qualifies B as a finalized checkpoint.
contract EarlierFacts {
    error WrongBridge();
    error WrongEnd();
    error WrongObserver();
    error WrongCheckpoint();

    struct Evidence {
        bytes32 observer;
        bytes history;
        bytes finality;
        bytes proof;
    }

    struct Fact {
        uint64 finalizedEpoch;
        uint64 height;
        uint64 nativeTimeMs;
        uint32 rule;
        bool present;
        bytes record;
    }

    IStateBridge public immutable bridge;
    bytes32 public immutable bootstrap;

    constructor(IStateBridge source, bytes32 pin) {
        if (address(source).code.length == 0 || pin == 0 || source.bootstrap() != pin) revert WrongBridge();
        bridge = source;
        bootstrap = pin;
    }

    /// The caller selects both block roots and the exact key. The proof service
    /// supplies the intermediate state, history witness and two independent paths.
    function value(
        bytes32 endRoot,
        StateFields calldata state,
        bytes32 earlierRoot,
        bytes calldata key,
        Evidence calldata evidence
    ) external view returns (Fact memory fact) {
        if (bridge.bootstrap() != bootstrap) revert WrongBridge();
        FinalizedState memory end = bridge.latest();
        if (
            endRoot == 0 || end.blockRoot != endRoot || end.stateRoot == 0 || end.network == 0 || end.height == 0
                || end.nativeTimeMs == 0 || end.rule == 0 || end.rule > 19 || end.epoch == 0 || end.height > end.slot
        ) revert WrongEnd();

        // Authenticate the record and the observer's own metadata from one opening.
        bytes calldata v = StateProof.verify(evidence.observer, hex"0c1a", evidence.finality);
        if (v.length != 149 || bytes4(v[:4]) != 0x0c1a0001) revert WrongObserver();
        (uint64 height, uint64 time, uint64 epoch) = _observer(end, state, evidence);
        // CE(Finality v1) contains two justified checkpoints before the finalized one.
        fact.finalizedEpoch = uint64(bytes8(v[85:93]));
        if (
            earlierRoot == 0 || bytes32(v[93:125]) != earlierRoot || fact.finalizedEpoch == 0
                || fact.finalizedEpoch >= epoch
        ) revert WrongCheckpoint();

        fact.record = StateProof.verify(earlierRoot, key, evidence.proof);
        fact.present = fact.record.length != 0;
        bytes calldata f = evidence.proof[38:458];
        fact.rule = uint32(bytes4(f[32:36]));
        fact.height = uint64(bytes8(f[36:44]));
        fact.nativeTimeMs = uint64(bytes8(f[44:52]));
        // A missed boundary slot can leave the checkpoint block in an earlier epoch.
        if (
            bytes32(f[:32]) != end.network || fact.rule == 0 || fact.rule > 19 || fact.height == 0
                || fact.height >= height || fact.nativeTimeMs == 0 || fact.nativeTimeMs >= time
                || uint64(bytes8(f[52:60])) > fact.finalizedEpoch
        ) revert WrongCheckpoint();
    }

    function _observer(FinalizedState memory end, StateFields calldata state, Evidence calldata evidence)
        private
        pure
        returns (uint64 height, uint64 time, uint64 epoch)
    {
        bytes calldata f = evidence.finality[38:458];
        height = uint64(bytes8(f[36:44]));
        time = uint64(bytes8(f[44:52]));
        epoch = uint64(bytes8(f[52:60]));
        uint32 rule = uint32(bytes4(f[32:36]));
        if (evidence.observer == 0 || rule == 0 || rule > 19 || epoch > state.epoch) revert WrongObserver();

        // Only the network, height and block root are inputs to the ancestry
        // test. Do not import any other fields from a caller's claimed snapshot.
        FinalizedState memory locator;
        locator.network = bytes32(f[:32]);
        locator.height = height;
        locator.blockRoot = evidence.observer;
        bool advanced = NativeHistory.verify(locator, end, state, evidence.history);
        if (advanced) {
            if (time >= end.nativeTimeMs) revert WrongObserver();
        } else if (
            keccak256(
                    abi.encode(
                        keccak256("6529.BlockRoot.v1"), uint16(1), end.stateRoot, bytes32(evidence.finality[6:38])
                    )
                ) != end.blockRoot
        ) {
            revert WrongObserver();
        }
    }
}
