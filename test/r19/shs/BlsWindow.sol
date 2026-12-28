// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeRelay} from "../native/NativeRelay.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {NativeDuty} from "./NativeDuty.sol";

/// @notice Immutable BLS prefix for the isolated native SHS rehearsal.
/// @dev This schedule starts at midnight, with an exact parent in the
/// last slot of day 20746. A zero enrollment selects the registered mode,
/// requiring a state opening under the old finalized block. A nonzero
/// enrollment selects the separate externally pinned comparison trial.
/// Both require a roster finalized by the preceding native electorate.
contract BlsWindow is NativeRelay {
    using NativeRoster for NativeRoster.Day;
    error PastCutover();
    error NotReady();
    error WrongDuty();

    uint64 public constant START = 288;
    bytes32 public immutable configPin;
    bytes32 public immutable grantPin;
    bytes32 public immutable plan;
    bytes32 public immutable activation;

    constructor(bytes32 expected, Start memory start, bytes32 enrollment) NativeRelay(expected, start) {
        activation = start.activation;
        configPin = NativeDuty.configPin(
            NativeDuty.Config(start.state.networkId, start.activation, start.schedule[17], START, 1, 1)
        );
        grantPin = enrollment;
        plan = enrollment == 0
            ? keccak256(abi.encode(keccak256("6529.RegisteredShsWindow.v1"), expected, configPin))
            : keccak256(abi.encode(keccak256("6529.LocalShsWindow.v1"), expected, configPin, enrollment));
    }

    /// The BLS proposal path terminates at the cutover, including within
    /// a mixed batch. A pre-switch vote has its own inclusion rule.
    function relay(NativeEvidence.Frame[] calldata frames) public override {
        super.relay(frames);
        if (slot >= START) revert PastCutover();
    }

    function _ready() private view {
        if (
            block.chainid != 31337 || slot != START - 1 || state.finalized.root == 0 || authorized[20747] == 0
                || authorized[20747] != rosters[20747].root
        ) revert NotReady();
    }

    function config() external view returns (NativeDuty.Config memory) {
        return NativeDuty.Config(network, activation, schedule[17], START, 1, 1);
    }

    function ids(uint32 day) external view returns (bytes32[] memory) {
        _ready();
        if (day != 20746 && day != 20747) revert WrongDuty();
        return rosters[day].ids;
    }

    /// Native mix before the first slot of either epoch is immutable here.
    /// Every later seed must be derived from the SHS branch.
    function initialSeed(uint64 epoch) public view returns (bytes32) {
        _ready();
        if (epoch < 35 || epoch > 37) revert WrongDuty();
        return epoch == 37 ? mix : mixes[epoch - 2];
    }

    function weights(uint32 day) external view returns (Ffg.Weights memory) {
        _ready();
        if (day != 20746 && day != 20747) revert WrongDuty();
        NativeRoster.Day storage d = rosters[day];
        return Ffg.Weights(d.w, d.x, d.f, true);
    }

    function activeWeight(uint32 day, uint32 index) external view returns (uint64) {
        _ready();
        NativeRoster.Day storage d = rosters[day];
        if ((day != 20746 && day != 20747) || index >= d.ids.length) revert WrongDuty();
        return d.active[index] ? d.weights[index] : 0;
    }

    /// The caller derives the seed from accepted history, never from a relay.
    function committeeAt(uint64 atSlot, bytes32 seed) public view returns (uint32[] memory) {
        _ready();
        if (atSlot < START - 8 || atSlot >= 2 * START || seed == 0) revert WrongDuty();
        if (atSlot / 8 <= 37 && initialSeed(atSlot / 8) != seed) revert WrongDuty();
        return rosters[atSlot < START ? 20746 : 20747].committee(network, atSlot, seed);
    }

    function proposerAt(uint64 atSlot, bytes32 seed, uint32 index) external view returns (bytes32 id) {
        _ready();
        NativeRoster.Day storage d = rosters[20747];
        if (atSlot < START || atSlot >= 2 * START || seed == 0 || index >= d.ids.length) revert WrongDuty();
        if (atSlot / 8 <= 37 && initialSeed(atSlot / 8) != seed) revert WrongDuty();
        id = d.ids[index];
        // Rule 2 uses the weighted primary and has no backup or participation window.
        if (d.proposer(network, atSlot, seed, id, seen, 2, 0)) revert WrongDuty();
    }

    /// Only a duty from the last BLS epoch can enter the new day.
    /// The suffix must still apply its own one-time participation and
    /// native source and target checks before awarding any weight.
    function lateVote(uint64 included, bytes calldata encoded, bytes calldata point)
        external
        view
        returns (NativeEvidence.Vote memory vote, uint32[] memory indices)
    {
        if (encoded.length < 8) revert WrongDuty();
        // The native slot occupies exactly the first eight bytes.
        uint64 duty = uint64(bytes8(encoded[:8]));
        if (duty < START - 8 || duty >= START || included < START || included >= START + 8) revert WrongDuty();
        indices = committeeAt(duty, initialSeed(35));
        NativeRoster.Day storage d = rosters[20746];
        bytes[] memory keys = new bytes[](indices.length);
        for (uint256 i; i < indices.length; ++i) {
            keys[i] = d.keys[d.ids[indices[i]]];
        }
        vote = verifier.voteEvidence(encoded, point, network, d.root, keys);
    }
}
