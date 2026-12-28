// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {BlsWindow} from "./BlsWindow.sol";
import {NativeDuty as D} from "./NativeDuty.sol";
import {NativeShs} from "./NativeShs.sol";
import {RotationRoster} from "./RotationRoster.sol";

/// Two-day, gapless native duty rehearsal. The link contract is the
/// controller. It supplies an authenticated old-day fix and the last
/// accepted parent before each switch. No account can set a grant pin.
contract RotationDuties {
    error WrongController();
    error BadSetup();
    error WrongFix();
    error WrongRoster();
    error WrongRegistration();
    error InvalidDuty();
    error BadReveal();

    uint32 private constant FIRST = 20747;
    uint32 private constant SECOND = 20748;
    uint64 private constant DAY = 288;
    uint64 private constant T0 = 20746 * 86400000;

    struct Setup {
        D.Day grants;
        bytes32[] heads;
        NativeRoster.Entry[] entries;
        bytes rosterProof;
        bytes registration;
    }

    BlsWindow public immutable prefix;
    bytes32 public immutable network;
    NativeShs public immutable verifier;
    RotationRoster public immutable lists;
    address public immutable controller;
    mapping(uint32 => bytes32) public roster;
    mapping(uint32 => bytes32) public manifest;

    // One shared enrollment preserves role, identity and leaf ranges
    // across the change of keys. The day selects the exact row and head.
    D.Enrollment private enrollment;
    mapping(uint32 => D.Grant[]) private grants;
    mapping(uint32 => bytes32[]) private heads;

    constructor(BlsWindow w, NativeShs v, RotationRoster cache) {
        if (
            block.chainid != 31337 || address(v).code.length == 0 || address(cache).code.length == 0
                || w.grantPin() != 0 || w.height() != 287 || w.slot() != 287 || D.configPin(w.config()) != w.configPin()
        ) revert BadSetup();
        controller = msg.sender;
        prefix = w;
        network = w.network();
        verifier = v;
        lists = cache;
    }

    /// StateProof.verify has already authenticated the exact StateFields
    /// bytes in both openings. Fix and activation are 24 slots apart.
    function _fix(uint32 day, uint64 start, bytes32 incoming, bytes calldata fields) private view {
        uint64 slot = start - 24;
        bytes32 outgoing = day == FIRST ? prefix.authorized(FIRST - 1) : roster[FIRST];
        if (
            bytes32(fields[:32]) != network || uint32(bytes4(fields[32:36])) != day - FIRST + 1
                || uint64(bytes8(fields[36:44])) != slot || uint64(bytes8(fields[44:52])) != T0 + slot * 300000
                || uint64(bytes8(fields[52:60])) != slot / 8 || bytes32(fields[252:284]) != outgoing
                || bytes32(fields[284:316]) != incoming || uint64(bytes8(fields[316:324])) != start
                || bytes32(fields[388:420]) != prefix.schedule(day - FIRST)
        ) revert WrongFix();
    }

    /// Open the record and independently reconstruct its list. The list
    /// root binds its Merkle-sum top and W/X/F. Accounts and flags occupy
    /// separate fields in the native registration record.
    function _roster(bytes32 root, Setup calldata setup) private returns (bytes32[] memory ids) {
        uint32 day = setup.grants.day;
        bytes32 incoming = setup.grants.rosterRoot;
        bytes calldata v = StateProof.verify(root, abi.encodePacked(uint16(0x0c17), day), setup.rosterProof);
        if (
            v.length != 101 || bytes4(v[:4]) != 0x0c170001 || bytes32(v[4:36]) != incoming
                || uint32(bytes4(v[68:72])) != setup.entries.length || uint8(v[100]) > 3
        ) revert WrongRoster();
        lists.install(day, incoming, setup.entries);
        Ffg.Weights memory weights = lists.weights(incoming);
        if (
            !weights.present || uint32(bytes4(v[72:76])) != lists.accountCount(incoming)
                || uint64(bytes8(v[76:84])) != weights.w || uint64(bytes8(v[84:92])) != weights.x
                || uint64(bytes8(v[92:100])) != weights.f
                || keccak256(
                        abi.encode(
                            keccak256("6529.ChainRosterRoot.v1"),
                            day,
                            setup.entries.length,
                            bytes32(v[36:68]),
                            weights.w,
                            weights.x,
                            weights.f
                        )
                    ) != incoming
        ) revert WrongRoster();
        ids = lists.ids(incoming);
    }

    function _registration(bytes32 root, bytes32 parent, uint64 start, Setup calldata setup)
        private
        view
        returns (bytes32 assignment, bytes32 pin)
    {
        uint32 day = setup.grants.day;
        bytes calldata v = StateProof.verify(root, abi.encodePacked(uint16(0x0c28), day), setup.registration);
        _fix(day, start, setup.grants.rosterRoot, setup.registration[38:458]);
        bytes32 config = prefix.configPin();
        if (
            v.length != 152 || bytes4(v[:4]) != 0x0c280001 || bytes32(v[4:36]) != config
                || bytes32(v[36:68]) != setup.grants.rosterRoot || uint32(bytes4(v[132:136])) != setup.entries.length
                || uint64(bytes8(v[136:144])) != start || uint64(bytes8(v[144:152])) != start + DAY
        ) revert WrongRegistration();
        assignment = bytes32(v[68:100]);
        bytes32 openings =
            keccak256(abi.encode(keccak256("6529.TrialOpenings.v1"), assignment, start / 8, DAY / 8, setup.heads));
        if (assignment == 0 || bytes32(v[100:132]) != openings) revert WrongRegistration();
        pin = keccak256(abi.encode(keccak256("6529.TrialManifest.v1"), config, assignment, openings, parent, uint16(1)));
    }

    /// For the second day, the calling link must first verify the native
    /// finality of block 552 and its ancestry to the signed parent at 575.
    function install(bytes32 finalizedRoot, bytes32 parent, Setup calldata setup) external {
        if (msg.sender != controller) revert WrongController();
        uint32 day = setup.grants.day;
        uint256 count = setup.entries.length;
        if (
            block.chainid != 31337 || finalizedRoot == 0 || parent == 0 || parent == finalizedRoot || day < FIRST
                || day > SECOND || roster[day] != 0 || setup.grants.rosterRoot == 0 || count == 0 || count > 8
                || count != setup.grants.grants.length || count != setup.heads.length
        ) revert BadSetup();
        if (day == FIRST) {
            (bytes32 root, uint64 epoch, uint64 slot, uint64 height, uint32 rule,) = prefix.latest();
            if (
                finalizedRoot != root || epoch != 33 || slot != 264 || height != 264 || rule != 1
                    || parent != prefix.head() || setup.grants.rosterRoot != prefix.authorized(FIRST)
            ) revert WrongFix();
        } else if (roster[FIRST] == 0) {
            revert WrongFix();
        }

        uint64 start = day == FIRST ? DAY : 2 * DAY;
        (bytes32 assignment, bytes32 pin) = _registration(finalizedRoot, parent, start, setup);
        bytes32[] memory ids = _roster(finalizedRoot, setup);
        D.bindIndexedDay(
            enrollment,
            prefix.config(),
            D.Clock(20746, 288, 8, 2),
            setup.grants,
            assignment,
            setup.grants.rosterRoot,
            ids
        );
        for (uint256 i; i < count; ++i) {
            D.Grant calldata row = setup.grants.grants[i];
            if (row.firstSlot != start || row.slotCount != DAY || setup.heads[i] == 0) revert WrongRegistration();
            grants[day].push(row);
            heads[day].push(setup.heads[i]);
        }
        roster[day] = setup.grants.rosterRoot;
        manifest[day] = pin;
    }

    function _day(uint64 duty, uint32 index) private view returns (uint32 day) {
        if (block.chainid != 31337 || duty < DAY || duty >= 3 * DAY) revert InvalidDuty();
        day = duty < 2 * DAY ? FIRST : SECOND;
        if (index >= grants[day].length) revert InvalidDuty();
    }

    function _check(
        uint32 day,
        uint8 role,
        uint64 duty,
        uint64 included,
        uint32 index,
        bytes32 digest,
        bytes calldata sig
    ) private view {
        D.Grant memory row = grants[day][index];
        if (!D.verifyIndexedDuty(
                enrollment, verifier, prefix.config(), row, role, duty, included, index, row.keyId, digest, sig
            )) revert InvalidDuty();
    }

    /// The link independently checks the native proposer draw.
    function checkProposal(uint64 atSlot, uint32 index, bytes32 blockRoot, bytes calldata sig) external view {
        if (blockRoot == 0) revert InvalidDuty();
        bytes32 digest = keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), network, atSlot, blockRoot));
        _check(_day(atSlot, index), D.PROPOSAL, atSlot, atSlot, index, digest, sig);
    }

    function revealed(uint64 atSlot, uint32 index, bytes32 opening, bytes32 previous, bytes calldata sig)
        external
        view
        returns (bytes32)
    {
        uint32 day = _day(atSlot, index);
        if (opening == 0) revert BadReveal();
        bytes32 h = opening;
        for (uint64 i; i <= (atSlot % DAY) / 8; ++i) {
            h = keccak256(abi.encodePacked(h));
        }
        if (h != heads[day][index]) revert BadReveal();
        bytes32 digest = keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), network, atSlot / 8));
        _check(day, D.RANDAO, atSlot, atSlot, index, digest, sig);
        return
            keccak256(abi.encode(keccak256("6529.ChainRandaoMix.v1"), previous, keccak256(abi.encodePacked(opening))));
    }

    /// The duty slot selects the committee, weight, grant and leaf. A vote
    /// at slot 575 retains that assignment when included at slot 576.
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
        uint32 day = _day(duty, index);
        if (included != duty + 1 || included >= 3 * DAY || sourceEpoch >= duty / 8 || parent == 0 || target == 0) {
            revert InvalidDuty();
        }
        bytes32 root = roster[day];
        uint32[] memory committee = lists.committeeAt(root, network, duty, seed);
        if (committee.length != 1 || committee[0] != index) revert InvalidDuty();
        digest = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"), network, duty, parent, sourceEpoch, source, duty / 8, target, root
            )
        );
        _check(day, D.VOTE, duty, included, index, digest, sig);
        weight = lists.activeWeight(root, index);
        if (weight == 0) revert InvalidDuty();
    }
}
