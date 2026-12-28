// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IStateBridge, FinalizedState} from "./IStateBridge.sol";
import {NativeRelay} from "../native/NativeRelay.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {StateFields, StateV2} from "../../../src/StateV2.sol";

/// Reference implementation on one pinned synthetic branch. The source
/// processes the signed history, including its votes. Application updates
/// may skip any number of finalized results. The cost of processing the
/// intervening history at the source is still linear. Local tests only.
contract ReferenceBridge is IStateBridge {
    error WrongSource();
    error Uninitialized();
    error WrongParent();
    error NotNewer();
    error WrongFinalizedState();

    bytes32 public immutable bootstrap;
    NativeRelay public immutable source;
    FinalizedState private current;

    constructor(NativeRelay nativeSource, bytes32 expectedBootstrap) {
        if (
            block.chainid != 31337 || address(nativeSource).code.length == 0 || expectedBootstrap == 0
                || nativeSource.bootstrap() != expectedBootstrap
        ) revert WrongSource();
        bootstrap = expectedBootstrap;
        source = nativeSource;
    }

    function latest() external view returns (FinalizedState memory) {
        if (current.height == 0) revert Uninitialized();
        return current;
    }

    /// The optional suffix advances the same public verifier. Preloading
    /// history cannot change the application commitment until the signed
    /// target is both finalized and opened. Anyone may perform both steps.
    function advance(bytes calldata evidence) external returns (FinalizedState memory next) {
        if (block.chainid != 31337 || source.bootstrap() != bootstrap) revert WrongSource();
        (bytes32 previous, NativeEvidence.Frame[] memory frames, StateFields memory fields, bytes32 headerFields) =
            abi.decode(evidence, (bytes32, NativeEvidence.Frame[], StateFields, bytes32));
        if (previous != current.blockRoot) revert WrongParent();
        if (frames.length != 0) source.relay(frames);

        (next.blockRoot, next.epoch, next.slot, next.height, next.rule, next.nativeTimeMs) = source.latest();
        if (
            next.height <= current.height || next.slot <= current.slot || next.epoch <= current.epoch
                || next.nativeTimeMs <= current.nativeTimeMs
        ) revert NotNewer();
        next.stateRoot = StateV2.hash(fields);
        next.network = fields.networkId;
        next.scheduleRoot = fields.ruleScheduleRoot;
        next.rosterRoot = fields.rosterRoot;
        next.verifierVersion = 1;
        if (
            keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), next.stateRoot, headerFields))
                    != next.blockRoot || next.network != source.network() || fields.height != next.height
                || fields.epoch != next.slot / 8 || fields.nativeTime != next.nativeTimeMs
                || fields.ruleVersion != next.rule || next.scheduleRoot != source.schedule(next.rule - 1)
                || next.rosterRoot != source.authorized(uint32(20745) + next.rule)
        ) revert WrongFinalizedState();
        // The pinned NativeRelay holds the working vote state. Bind the
        // checkpoint to E itself, never a later tentative confirming head.
        // This identifier alone cannot resume a verifier from scratch.
        next.continuation = keccak256(
            abi.encode(bootstrap, next.blockRoot, next.stateRoot, next.epoch, next.rosterRoot, next.scheduleRoot)
        );
        current = next;
        emit Advanced(next.blockRoot, next.height, next.stateRoot, next.nativeTimeMs);
    }
}
