// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeEnrollment as E} from "./NativeEnrollment.sol";
import {NativeDuty as D} from "./NativeDuty.sol";
import {ShsVm} from "./NativeShs.t.sol";

/// Unit tests build synthetic registration trees around the first trial's
/// public keys. The first trial itself never had an on-chain registration.
contract NativeEnrollmentTest {
    ShsVm private constant VM = ShsVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant CONFIG = 0xf531f09d04e4d6dd15c6c9171a669a416c42fecbe6b8fc5352cc06b2b415e53b;
    bytes32 private constant GRANT = 0x1d3135ac3109b27d2a9becf2748c6c3fc386078da89912a62090dc9e98f2312b;
    bytes32 private constant OPENINGS = 0x77fb1a25af16ff5b3fab5ae3a57d60dcff0d545ea0b78c17dda9b889af79b10b;
    bytes32 private constant ACTIVE = 0x41e6bc46e722ffad25af19556a35515193db1d56a68b7797d64c98edb313d5a0;
    bytes6 private constant KEY = 0x0c280000510b;
    E private verifier;

    struct Sample {
        E.Anchor prior;
        D.Config config;
        D.Day day;
        bytes32[] heads;
        StateFields fields;
        bytes value;
    }

    function setUp() public {
        verifier = new E();
    }

    function _sample() private view returns (Sample memory s) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/trial-01.abi");
        require(sha256(data) == 0xb79dc735292f9de642279df17b40f6c09da9f0c40028232ad908d918f91d8ab8);
        (s.config, s.day, s.heads) = abi.decode(data, (D.Config, D.Day, bytes32[]));
        require(s.config.scheduleRoot != ACTIVE && s.day.day == 20747);
        s.prior = E.Anchor(0, 264, ACTIVE, s.day.rosterRoot);
        s.fields.networkId = s.config.networkId;
        s.fields.ruleVersion = 1;
        s.fields.height = 263;
        s.fields.nativeTime = 20746 * 86400000 + 264 * 300000;
        s.fields.epoch = 33;
        s.fields.nextRosterRoot = s.day.rosterRoot;
        s.fields.nextRosterHeight = 288;
        s.fields.ruleScheduleRoot = ACTIVE;
        s.value = abi.encodePacked(
            hex"0c280001", CONFIG, s.day.rosterRoot, GRANT, OPENINGS, uint32(6), uint64(288), uint64(352)
        );
    }

    function _fields(StateFields memory f) private pure returns (bytes memory) {
        return bytes.concat(
            abi.encodePacked(
                f.networkId, f.ruleVersion, f.height, f.nativeTime, f.epoch, f.appStateRoot, f.registrationRoot
            ),
            abi.encodePacked(f.tdhAccountingRoot, f.tdhExportHash, f.tdhExportAcc, f.ethInputRoot, f.rosterRoot),
            abi.encodePacked(f.nextRosterRoot, f.nextRosterHeight, f.outboxRoot, f.txHistoryAcc, f.ruleScheduleRoot)
        );
    }

    /// Commit the supplied record again, so the negative tests reach the
    /// typed checks after successful membership and block verification.
    function _prove(Sample memory s, bytes6 key) private pure returns (bytes memory proof) {
        bytes32 top;
        uint64 count;
        bytes memory terminal;
        if (s.value.length == 0) {
            terminal = hex"0000000200";
        } else {
            bytes32 path = keccak256(abi.encodePacked(keccak256("6529.StatePath.v1"), key));
            top = keccak256(abi.encode(keccak256("6529.StateLeaf.v1"), path, keccak256(s.value)));
            count = 1;
            // Only the 152-byte sample and its short variants are used.
            // forge-lint: disable-next-line(unsafe-typecast)
            terminal = abi.encodePacked(hex"01", uint32(s.value.length), s.value, hex"00000100");
        }
        s.fields.registrationRoot = keccak256(abi.encode(keccak256("6529.RegistrationRoot.v1"), count, top));
        bytes32 header = keccak256("synthetic registration header");
        s.prior.blockRoot =
            keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), StateV2.hash(s.fields), header));
        return bytes.concat(
            hex"411400010001",
            header,
            _fields(s.fields),
            abi.encodePacked(uint8(2), count, top, uint32(6), key, terminal, bytes32(0), uint32(0))
        );
    }

    function _reject(Sample memory s, bytes memory proof, bytes4 reason) private {
        VM.expectRevert(reason);
        verifier.verify(s.prior, s.config, s.day, s.heads, proof);
    }

    function testSyntheticRegistrationWithSkippedSlot() public view {
        Sample memory s = _sample();
        bytes memory proof = _prove(s, KEY);
        // chain-state 756669ad Tree::prove and StateProof::encode with
        // one raw registration entry, the synthetic fields and header above.
        require(sha256(proof) == 0xbb4969cbfea41edc29750a3889c366eb2946ef9a86767ebc9b59ae1481e8c3bc);
        require(s.prior.blockRoot == 0xcf7b46c38c20450b5218811f4c600917a834b98285e14b36c3847432f87498f4);
        (bytes32 grant, bytes32 openings, uint64 until) = verifier.verify(s.prior, s.config, s.day, s.heads, proof);
        require(grant == GRANT && openings == OPENINGS && until == 352);
    }

    function testRegistrationMustBePresentAtExactKeyAndRoot() public {
        Sample memory s = _sample();
        bytes memory proof = _prove(s, KEY);
        s.prior.blockRoot ^= bytes32(uint256(1));
        _reject(s, proof, StateProof.WrongBlock.selector);
        s.prior.blockRoot = 0;
        _reject(s, proof, E.WrongAnchor.selector);
        _reject(s, _prove(s, 0x0c280000510a), StateProof.WrongKey.selector);
        s.value = "";
        _reject(s, _prove(s, KEY), E.WrongRecord.selector);
    }

    function testVersionLengthAndEveryFieldAreBound() public {
        Sample memory s = _sample();
        uint8[8] memory offsets = [3, 4, 36, 68, 100, 135, 143, 151];
        for (uint256 i; i < offsets.length; ++i) {
            s.value[offsets[i]] ^= 0x01;
            _reject(s, _prove(s, KEY), E.WrongRecord.selector);
            s.value[offsets[i]] ^= 0x01;
        }
        s.value = bytes.concat(s.value, hex"00");
        _reject(s, _prove(s, KEY), E.WrongRecord.selector);
        s.value = hex"0c280001";
        _reject(s, _prove(s, KEY), E.WrongRecord.selector);
    }

    function testBothSchedulesAndNetworkMustMatch() public {
        Sample memory s = _sample();
        bytes memory proof = _prove(s, KEY);
        bytes32 full = s.config.scheduleRoot;
        s.config.scheduleRoot = ACTIVE;
        _reject(s, proof, E.WrongRecord.selector);
        s.config.scheduleRoot = full;
        s.prior.schedulePrefix = full;
        _reject(s, proof, E.WrongAnchor.selector);
        s.prior.schedulePrefix = ACTIVE;
        s.fields.networkId ^= bytes32(uint256(1));
        _reject(s, _prove(s, KEY), E.WrongAnchor.selector);
        s.fields.networkId = s.config.networkId;
        s.fields.ruleVersion = 2;
        _reject(s, _prove(s, KEY), E.WrongAnchor.selector);
    }

    function testNextCommitmentMustBeInTheSameBlock() public {
        Sample memory s = _sample();
        s.fields.nextRosterRoot ^= bytes32(uint256(1));
        _reject(s, _prove(s, KEY), E.WrongAnchor.selector);
        s.fields.nextRosterRoot = s.day.rosterRoot;
        s.fields.nextRosterHeight = 287;
        _reject(s, _prove(s, KEY), E.WrongAnchor.selector);
        s.fields.nextRosterHeight = 288;
        s.prior.nextRoster = 0;
        _reject(s, _prove(s, KEY), E.WrongAnchor.selector);
        s.prior.nextRoster = s.day.rosterRoot;
        s.day.rosterRoot ^= bytes32(uint256(1));
        _reject(s, _prove(s, KEY), E.WrongAnchor.selector);
    }

    function testPriorClockAndFixBoundary() public {
        Sample memory s = _sample();
        bytes memory proof = _prove(s, KEY);
        s.prior.slot = 263;
        _reject(s, proof, E.WrongAnchor.selector);
        s.prior.slot = 288;
        _reject(s, proof, E.WrongAnchor.selector);
        s.prior.slot = 265;
        _reject(s, proof, E.WrongAnchor.selector);
        s.prior.slot = 264;
        s.fields.epoch++;
        _reject(s, _prove(s, KEY), E.WrongAnchor.selector);
    }

    function testRoleKeysAndOpeningHeadsAreRecomputed() public {
        Sample memory s = _sample();
        bytes memory proof = _prove(s, KEY);
        for (uint256 role; role < 3; ++role) {
            s.day.grants[1].keys[role][0] ^= 0x01;
            _reject(s, proof, E.WrongRecord.selector);
            s.day.grants[1].keys[role][0] ^= 0x01;
        }
        s.heads[1] = s.heads[2];
        _reject(s, proof, E.WrongRecord.selector);
        s.heads[1] = 0;
        _reject(s, proof, E.WrongWindow.selector);
        s.heads = new bytes32[](0);
        _reject(s, proof, E.WrongWindow.selector);
    }

    function testNoReslicingKeyLifeOrActivation() public {
        Sample memory s = _sample();
        bytes memory proof = _prove(s, KEY);
        ++s.day.grants[1].firstSlot;
        _reject(s, proof, E.WrongWindow.selector);
        --s.day.grants[1].firstSlot;
        ++s.day.grants[1].slotCount;
        _reject(s, proof, E.WrongWindow.selector);
        --s.day.grants[1].slotCount;
        ++s.config.cutoverSlot;
        _reject(s, proof, E.WrongWindow.selector);
        --s.config.cutoverSlot;
        ++s.day.day;
        _reject(s, proof, E.WrongWindow.selector);
    }
}
