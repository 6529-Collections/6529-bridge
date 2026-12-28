// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {StateProof} from "../../src/r19/StateProof.sol";

/// Slots of the executed state that recorded E as final and the last
/// supporting evidence used to check it. The source authenticates each field.
/// The fields of E include the actual block time, even for a skipped slot.
struct Observation {
    FinalizedState selected;
    uint64 realizedAt;
    uint64 supportedThrough;
    bytes32 votingRoster;
}

interface IFinalizedArchive {
    function bootstrap() external view returns (bytes32);
    function observation(bytes32 blockRoot) external view returns (bytes32);
}

/// The native verifier calls _remember only at the end of successful
/// finality verification. There is no public root submission method.
/// Retain one word per accepted block. Anyone may keep and repeat the
/// public preimage from the event. No post-acceptance vote is required.
abstract contract FinalizedArchive is IFinalizedArchive {
    error BadObservation();

    mapping(bytes32 => bytes32) public observation;
    uint64 public lastHeight;
    event Remembered(bytes32 indexed blockRoot, bytes32 indexed commitment, Observation details);

    function _remember(Observation memory o) internal {
        FinalizedState memory s = o.selected;
        if (
            block.chainid != 31337 || s.blockRoot == 0 || s.network == 0 || s.stateRoot == 0 || s.rosterRoot == 0
                || s.nativeTimeMs == 0 || s.height == 0 || s.height > s.slot || s.epoch == 0 || s.rule == 0
                || s.scheduleRoot == 0 || s.verifierVersion == 0 || o.realizedAt <= s.slot
                || o.supportedThrough < o.realizedAt || o.votingRoster == 0
        ) revert BadObservation();
        bytes32 saved = keccak256(abi.encode(o));
        bytes32 known = observation[s.blockRoot];
        if (known != 0) {
            if (known != saved) revert BadObservation();
            return;
        }
        if (s.height <= lastHeight || saved == 0) revert BadObservation();
        lastHeight = s.height;
        observation[s.blockRoot] = saved;
        emit Remembered(s.blockRoot, saved, o);
    }
}

/// The caller pins a specific immutable verifier deployment and trust
/// anchor independently of the proof service. Only a single reviewed
/// native rule and schedule are in scope for each reader.
abstract contract PinnedReader {
    error WrongOrigin();
    error Unavailable();
    error WrongCheckpoint();

    struct Origin {
        IFinalizedArchive archive;
        bytes32 runtime;
        bytes32 bootstrap;
        bytes32 network;
        bytes32 schedule;
        uint32 verifierVersion;
    }

    IFinalizedArchive public immutable archive;
    bytes32 public immutable archiveCode;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    bytes32 public immutable schedule;
    uint32 public immutable verifierVersion;

    constructor(Origin memory origin) {
        if (
            block.chainid != 31337 || address(origin.archive).code.length == 0
                || address(origin.archive).codehash != origin.runtime || origin.bootstrap == 0
                || origin.archive.bootstrap() != origin.bootstrap || origin.network == 0 || origin.schedule == 0
                || origin.verifierVersion == 0
        ) revert WrongOrigin();
        archive = origin.archive;
        archiveCode = origin.runtime;
        bootstrap = origin.bootstrap;
        network = origin.network;
        schedule = origin.schedule;
        verifierVersion = origin.verifierVersion;
    }

    /// Only a separately compiled, independently pinned test reader can override this version.
    function _sourceRule() internal pure virtual returns (uint32) {
        return 20;
    }

    function _checkObservation(Observation calldata o) internal view {
        if (block.chainid != 31337 || address(archive).codehash != archiveCode || archive.bootstrap() != bootstrap) {
            revert WrongOrigin();
        }
        FinalizedState calldata s = o.selected;
        bytes32 known = archive.observation(s.blockRoot);
        if (known == 0 || known != keccak256(abi.encode(o))) revert Unavailable();
        if (
            s.rule != _sourceRule() || s.network != network || s.scheduleRoot != schedule
                || s.verifierVersion != verifierVersion
        ) revert WrongCheckpoint();
    }

    function _open(Observation calldata o, bytes memory key, bytes calldata proof)
        internal
        view
        returns (bytes calldata value)
    {
        _checkObservation(o);
        FinalizedState calldata s = o.selected;
        value = StateProof.verify(s.blockRoot, key, proof);
        bytes calldata f = proof[38:458];
        if (
            keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), s.stateRoot, bytes32(proof[6:38])))
                    != s.blockRoot || bytes32(f[:32]) != network || uint32(bytes4(f[32:36])) != _sourceRule()
                || uint64(bytes8(f[36:44])) != s.height || uint64(bytes8(f[44:52])) != s.nativeTimeMs
                || uint64(bytes8(f[52:60])) > s.epoch || bytes32(f[252:284]) != s.rosterRoot
                || bytes32(f[388:420]) != schedule
        ) revert WrongCheckpoint();
    }
}
