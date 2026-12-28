// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {BlsWindow} from "../../test/r19/shs/BlsWindow.sol";
import {NativeDuty as Duty} from "../../test/r19/shs/NativeDuty.sol";
import {NativeEnrollment} from "../../test/r19/shs/NativeEnrollment.sol";
import {NativeShs} from "../../test/r19/shs/NativeShs.sol";

/// Read-only public fixture data. A leading STOP makes a call inert.
contract SeatsRows {
    constructor(bytes memory data) {
        bytes memory code = bytes.concat(hex"00", data);
        assembly ("memory-safe") {
            return(add(code, 32), mload(code))
        }
    }
}

/// One registered 64-seat synthetic day, limited to its first 64 physical slots.
/// The caller must independently bind the old BLS window, derive the epoch seed
/// from accepted history, and enforce first participation and finality.
contract SeatsDuties {
    error BadSetup();
    error BadReveal();
    error InvalidDuty();

    bytes32 private constant CONFIG = 0x57cf16ecdddd0e3d048a7155f4004bf12f73f4d7036e68b54ddca6292b64c7bf;
    uint256 private constant COUNT = 64;
    // key ID (32), vote/proposal/RANDAO keys (40 each), opening head (32)
    uint256 private constant WIDTH = 184;
    BlsWindow public immutable prefix;
    bytes32 public immutable manifest;
    bytes32 public immutable roster;
    bytes32 public immutable network;
    NativeShs public immutable verifier;
    address private immutable table;
    Duty.Enrollment private enrolled;

    constructor(BlsWindow window, bytes memory packed, bytes memory init, bytes memory registration) {
        if (
            block.chainid != 31337 || packed.length != COUNT * WIDTH || window.grantPin() != 0 || window.slot() != 287
                || window.configPin() != CONFIG
        ) revert BadSetup();
        // Decode from exactly the same immutable bytes used to look up each duty.
        table = address(new SeatsRows(packed));
        Duty.Day memory day = Duty.Day(20747, window.authorized(20747), new Duty.Grant[](COUNT));
        bytes32[] memory heads = new bytes32[](COUNT);
        for (uint32 i; i < COUNT; ++i) {
            (day.grants[i], heads[i]) = _row(i);
        }
        Duty.Config memory c = window.config();
        if (Duty.configPin(c) != CONFIG || c.cutoverSlot != 288) revert BadSetup();
        bytes32 incoming = day.rosterRoot;
        (bytes32 root, uint64 epoch, uint64 atSlot, uint64 height, uint32 rule,) = window.latest();
        if (epoch != 33 || atSlot != 264 || height != 264 || rule != 1) revert BadSetup();
        NativeEnrollment.Anchor memory prior = NativeEnrollment.Anchor(root, atSlot, window.schedule(0), incoming);
        (bytes32 assignment, bytes32 promises, uint64 until) =
            (new NativeEnrollment()).verify(prior, c, day, heads, registration);
        if (until != 352 || assignment == 0) revert BadSetup();
        Duty.bindIndexedDay(enrolled, c, Duty.Clock(20746, 288, 8, 2), day, assignment, incoming, window.ids(20747));
        manifest = keccak256(
            abi.encode(keccak256("6529.TrialManifest.v1"), CONFIG, assignment, promises, window.head(), uint16(1))
        );
        if (manifest == 0) revert BadSetup();
        verifier = new NativeShs(init);
        prefix = window;
        network = c.networkId;
        roster = incoming;
    }

    function _row(uint32 index) private view returns (Duty.Grant memory grant, bytes32 head) {
        if (index >= COUNT) revert InvalidDuty();
        address data = table;
        uint256 start = 1 + WIDTH * index;
        bytes32 id;
        assembly ("memory-safe") {
            extcodecopy(data, 0, start, 32)
            id := mload(0)
            extcodecopy(data, 0, add(start, 152), 32)
            head := mload(0)
        }
        grant.keyId = id;
        grant.firstSlot = 288;
        grant.slotCount = 64;
        for (uint256 i; i < 3; ++i) {
            bytes memory key = new bytes(40);
            uint256 offset = start + 32 + 40 * i;
            assembly ("memory-safe") {
                extcodecopy(data, add(key, 32), offset, 40)
            }
            grant.keys[i] = key;
        }
    }

    function _check(uint8 role, uint64 duty, uint64 included, uint32 index, bytes32 digest, bytes calldata sig)
        private
        view
        returns (bytes32 id, bytes32 head)
    {
        if (block.chainid != 31337 || duty < 288 || duty >= 352 || included >= 352) revert InvalidDuty();
        Duty.Grant memory g;
        (g, head) = _row(index);
        id = g.keyId;
        if (!Duty.verifyIndexedDuty(
                enrolled, verifier, prefix.config(), g, role, duty, included, index, id, digest, sig
            )) {
            revert InvalidDuty();
        }
    }

    function checkProposal(uint64 atSlot, bytes32 seed, uint32 index, bytes32 blockRoot, bytes calldata sig)
        external
        view
    {
        if (blockRoot == 0) revert InvalidDuty();
        bytes32 proposer = prefix.proposerAt(atSlot, seed, index);
        bytes32 digest = keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), network, atSlot, blockRoot));
        (bytes32 id,) = _check(2, atSlot, atSlot, index, digest, sig);
        if (id != proposer) revert InvalidDuty();
    }

    function revealed(uint64 atSlot, uint32 index, bytes32 opening, bytes32 previous, bytes calldata sig)
        external
        view
        returns (bytes32)
    {
        if (opening == 0) revert BadReveal();
        uint64 epoch = atSlot / 8;
        bytes32 digest = keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), network, epoch));
        (, bytes32 head) = _check(3, atSlot, atSlot, index, digest, sig);
        bytes32 h = opening;
        for (uint64 e = 36; e <= epoch; ++e) {
            h = keccak256(abi.encodePacked(h));
        }
        if (h != head) revert BadReveal();
        return
            keccak256(abi.encode(keccak256("6529.ChainRandaoMix.v1"), previous, keccak256(abi.encodePacked(opening))));
    }

    function _votes(
        uint64 duty,
        uint64 included,
        bytes32 seed,
        bytes32 parent,
        uint64 sourceEpoch,
        bytes32 source,
        bytes32 target
    ) private view returns (bytes32 digest, uint256 eligible) {
        if (duty < 288 || duty >= 352 || included != duty + 1 || sourceEpoch >= duty / 8 || parent == 0 || target == 0)
        {
            revert InvalidDuty();
        }
        uint32[] memory committee = prefix.committeeAt(duty, seed);
        if (committee.length != 8) revert InvalidDuty();
        for (uint256 i; i < committee.length; ++i) {
            uint256 bit = uint256(1) << committee[i];
            if (committee[i] >= COUNT || eligible & bit != 0) revert InvalidDuty();
            eligible |= bit;
        }
        digest = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"), network, duty, parent, sourceEpoch, source, duty / 8, target, roster
            )
        );
    }

    function _vote(uint64 duty, uint64 included, uint32 index, uint256 eligible, bytes32 digest, bytes calldata sig)
        private
        view
        returns (uint64 weight)
    {
        if (eligible & (uint256(1) << index) == 0) revert InvalidDuty();
        _check(1, duty, included, index, digest, sig);
        weight = prefix.activeWeight(20747, index);
        if (weight == 0) revert InvalidDuty();
    }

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
        uint256 eligible;
        (digest, eligible) = _votes(duty, included, seed, parent, sourceEpoch, source, target);
        weight = _vote(duty, included, index, eligible, digest, sig);
    }

    /// The caller authenticates the exact list and absence pattern from the body.
    function checkVotes(
        uint64 duty,
        uint64 included,
        uint32[] calldata indices,
        bytes32 seed,
        bytes32 parent,
        uint64 sourceEpoch,
        bytes32 source,
        bytes32 target,
        bytes[] calldata sigs
    ) external view returns (bytes32 digest, uint64 totalWeight) {
        if (indices.length == 0 || indices.length > 8 || sigs.length != indices.length) {
            revert InvalidDuty();
        }
        uint256 eligible;
        (digest, eligible) = _votes(duty, included, seed, parent, sourceEpoch, source, target);
        for (uint256 i; i < indices.length; ++i) {
            if (i != 0 && indices[i] <= indices[i - 1]) revert InvalidDuty();
            totalWeight += _vote(duty, included, indices[i], eligible, digest, sigs[i]);
        }
    }
}
