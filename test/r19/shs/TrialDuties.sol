// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeShs} from "./NativeShs.sol";
import {NativeDuty} from "./NativeDuty.sol";
import {BlsWindow} from "./BlsWindow.sol";
import {NativeEnrollment} from "./NativeEnrollment.sol";

/// @notice Authentication primitives for eight synthetic epochs, one native list.
/// @dev The independently pinned BlsWindow chooses exactly one enrollment mode.
/// A public duty is never finality by itself.
contract TrialDuties {
    error BadSetup();
    error BadReveal();
    error InvalidDuty();

    BlsWindow public immutable prefix;
    bytes32 public immutable manifest;
    bytes32 public immutable roster;
    bytes32 public immutable network;
    NativeShs public immutable verifier;
    NativeDuty.Enrollment private enrolled;
    NativeDuty.Grant[] private grants;
    bytes32[] private heads;

    constructor(
        BlsWindow window,
        bytes32 expected,
        NativeDuty.Day memory day,
        bytes32[] memory openings,
        bytes memory init,
        bytes memory registration
    ) {
        if (block.chainid != 31337 || day.day != 20747 || openings.length != day.grants.length) revert BadSetup();
        NativeDuty.Config memory c = window.config();
        bytes32 incoming = window.authorized(20747);
        bytes32 config = NativeDuty.configPin(c);
        if (config != window.configPin() || c.cutoverSlot != 288) revert BadSetup();
        bytes32 assignment = window.grantPin();
        bytes32 promises;
        if (assignment == 0) {
            // The receipt must be under the old, already finalized root.
            // Neither the registration proof nor a new key can choose that root.
            if (expected != 0 || registration.length == 0) revert BadSetup();
            (bytes32 root, uint64 epoch, uint64 atSlot, uint64 height, uint32 rule,) = window.latest();
            if (window.slot() != 287 || epoch != 33 || atSlot != 264 || height != 264 || rule != 1) revert BadSetup();
            NativeEnrollment.Anchor memory prior = NativeEnrollment.Anchor(root, atSlot, window.schedule(0), incoming);
            uint64 until;
            (assignment, promises, until) = (new NativeEnrollment()).verify(prior, c, day, openings, registration);
            if (until != 352 || assignment == 0) revert BadSetup();
        } else {
            if (expected == 0 || registration.length != 0) revert BadSetup();
            promises =
                keccak256(abi.encode(keccak256("6529.TrialOpenings.v1"), assignment, uint64(36), uint64(8), openings));
        }
        bytes32 pin = keccak256(
            abi.encode(keccak256("6529.TrialManifest.v1"), config, assignment, promises, window.head(), uint16(1))
        );
        if (pin == 0 || (expected != 0 && pin != expected)) revert BadSetup();
        NativeDuty.bindIndexedDay(
            enrolled, c, NativeDuty.Clock(20746, 288, 8, 2), day, assignment, incoming, window.ids(20747)
        );
        for (uint256 i; i < day.grants.length; ++i) {
            if (day.grants[i].firstSlot != 288 || day.grants[i].slotCount != 64 || openings[i] == 0) revert BadSetup();
            grants.push(day.grants[i]);
            heads.push(openings[i]);
        }
        verifier = new NativeShs(init);
        prefix = window;
        network = c.networkId;
        manifest = pin;
        roster = incoming;
    }

    function _check(uint8 role, uint64 duty, uint64 included, uint32 index, bytes32 digest, bytes calldata sig)
        private
        view
    {
        if (block.chainid != 31337 || index >= grants.length || duty < 288 || duty >= 352 || included >= 352) {
            revert InvalidDuty();
        }
        NativeDuty.Grant memory g = grants[index];
        if (!NativeDuty.verifyIndexedDuty(
                enrolled, verifier, prefix.config(), g, role, duty, included, index, g.keyId, digest, sig
            )) {
            revert InvalidDuty();
        }
    }

    function checkProposal(uint64 atSlot, bytes32 seed, uint32 index, bytes32 blockRoot, bytes calldata sig)
        external
        view
    {
        bytes32 id = prefix.proposerAt(atSlot, seed, index);
        if (blockRoot == 0 || id != grants[index].keyId) revert InvalidDuty();
        bytes32 digest = keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), network, atSlot, blockRoot));
        _check(2, atSlot, atSlot, index, digest, sig);
    }

    /// The native epoch selects a precommitted opening. The physical
    /// proposal slot selects the RANDAO authentication leaf. No signature
    /// bytes enter the mix.
    function revealed(uint64 atSlot, uint32 index, bytes32 opening, bytes32 previous, bytes calldata sig)
        external
        view
        returns (bytes32)
    {
        if (atSlot < 288 || atSlot >= 352 || index >= heads.length || opening == 0) revert BadReveal();
        uint64 epoch = atSlot / 8;
        bytes32 h = opening;
        for (uint64 e = 36; e <= epoch; ++e) {
            h = keccak256(abi.encodePacked(h));
        }
        if (h != heads[index]) revert BadReveal();
        _check(3, atSlot, atSlot, index, keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), network, epoch)), sig);
        return
            keccak256(abi.encode(keccak256("6529.ChainRandaoMix.v1"), previous, keccak256(abi.encodePacked(opening))));
    }

    /// The consensus caller supplies the actual parent, justified source
    /// and epoch target, and handles first inclusion and previous-day votes.
    function checkVote(
        uint64 duty,
        uint64 included,
        uint32 index,
        bytes32 seed,
        bytes32 parent,
        uint64 sourceEpoch,
        bytes32 source,
        bytes32 target,
        bytes calldata sig
    ) external view returns (bytes32 digest, uint64 weight) {
        if (duty < 288 || duty >= 352 || included != duty + 1 || sourceEpoch >= duty / 8 || parent == 0 || target == 0) revert InvalidDuty();
        uint32[] memory committee = prefix.committeeAt(duty, seed);
        // This rehearsal accepts one non-empty voter per slot at most.
        if (committee.length != 1 || committee[0] != index) revert InvalidDuty();
        digest = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"), network, duty, parent, sourceEpoch, source, duty / 8, target, roster
            )
        );
        _check(1, duty, included, index, digest, sig);
        weight = prefix.activeWeight(20747, index);
        if (weight == 0) revert InvalidDuty();
    }
}
