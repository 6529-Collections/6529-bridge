// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeDuty as D} from "./NativeDuty.sol";
import {NativeShs} from "./NativeShs.sol";
import {ShsVm} from "./NativeShs.t.sol";

/// Boundary checks use three published public keys with a synthetic
/// assignment. No signature in this test authorizes that assignment.
contract NativeDutyTest {
    ShsVm private constant VM = ShsVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant ID = keccak256("test key ID");
    bytes32 private constant ROOT = keccak256("test roster root");
    NativeShs private verifier;
    D.Enrollment private enrollment;

    function setUp() public {
        verifier = new NativeShs(VM.readFileBinary("fixtures/r19/lean-xmss/init.bin"));
    }

    function config() private pure returns (D.Config memory) {
        return D.Config(keccak256("network"), keccak256("activation"), keccak256("schedule"), 288, 1, 1);
    }

    function sample() private pure returns (D.Day memory day) {
        day.day = 20747;
        day.rosterRoot = ROOT;
        day.grants = new D.Grant[](1);
        D.Grant memory g = day.grants[0];
        g.keyId = ID;
        g.firstSlot = 288;
        g.slotCount = 512;
        // leanVM bindings-v0.26.0 public keys from reference.hex.
        g.keys[0] = hex"49aaa56647f1eedfaa5100a6b7128adc59ea6c85d8070604adf2611d6471814f7cc74c8b13c147dc";
        g.keys[1] = hex"5869020f579b758adf1a492e8cafccc1d59dcbfdc58ccfe36555b6d70708361adee97d1d4b0ddc5b";
        g.keys[2] = hex"6a58962bd9021f7edc8d5d0f427007c6bfa8ef83e6ba75b0e843a5c3659deedfbd0d1119bbcf584b";
    }

    function expected(D.Day memory day) private pure returns (bytes32) {
        return D.grantPin(D.configPin(config()), day);
    }

    function bind(D.Day memory day, bytes32 pin) external {
        bytes32[] memory ids = new bytes32[](1);
        ids[0] = ID;
        D.bindDay(enrollment, config(), D.Clock(20746, 288, 8, 2), day, pin, ROOT, ids);
    }

    function bindIndex(D.Day memory day, bytes32 pin) external {
        bytes32[] memory ids = new bytes32[](1);
        ids[0] = ID;
        D.bindIndexedDay(enrollment, config(), D.Clock(20746, 288, 8, 2), day, pin, ROOT, ids);
    }

    function indexedAttempt(D.Grant memory g, uint64 slot, uint64 included, uint32 index) external view {
        D.verifyIndexedDuty(enrollment, verifier, config(), g, D.VOTE, slot, included, index, ID, ROOT, hex"");
    }

    function indexedWithClock(D.Config memory c, D.Clock memory clock, D.Grant memory g, uint64 included)
        external
        view
    {
        D.verifyIndexedDuty(enrollment, verifier, c, clock, g, D.VOTE, 575, included, 0, ID, ROOT, hex"");
    }

    function testIndexNeedsThePinnedDayAndExactAssignment() public {
        D.Day memory day = sample();
        D.Grant memory g = day.grants[0];
        this.bind(day, expected(day));
        VM.expectRevert(D.WrongSigner.selector);
        this.indexedAttempt(g, 575, 583, 0);
        this.bindIndex(day, expected(day));
        VM.expectRevert(NativeShs.WrongEncoding.selector);
        this.indexedAttempt(g, 575, 583, 0);
        VM.expectRevert(D.WrongSlot.selector);
        this.indexedAttempt(g, 575, 584, 0);
        VM.expectRevert(D.WrongSigner.selector);
        this.indexedAttempt(g, 575, 583, 1);
        // A valid leaf range across midnight cannot enroll the next day.
        VM.expectRevert(D.WrongSigner.selector);
        this.indexedAttempt(g, 576, 577, 0);
        g.firstSlot++;
        VM.expectRevert(D.WrongGrant.selector);
        this.indexedAttempt(g, 575, 583, 0);
        g.firstSlot--;
        g.keys[2][0] ^= 0x01;
        VM.expectRevert(D.WrongGrant.selector);
        this.indexedAttempt(g, 575, 583, 0);
    }

    function testIndexBindsRegistrationClockAndResolvesInclusionRule() public {
        D.Day memory day = sample();
        D.Grant memory g = day.grants[0];
        this.bindIndex(day, expected(day));
        D.Config memory c = config();
        D.Clock memory clock = D.Clock(20746, 288, 8, 3);
        // The updated rule accepts one further epoch, then requires a signature.
        VM.expectRevert(NativeShs.WrongEncoding.selector);
        this.indexedWithClock(c, clock, g, 591);
        VM.expectRevert(D.WrongSlot.selector);
        this.indexedWithClock(c, clock, g, 592);
        clock.slotsPerEpoch = 16;
        VM.expectRevert(D.WrongGrant.selector);
        this.indexedWithClock(c, clock, g, 583);
        clock.slotsPerEpoch = 8;
        c.activation ^= bytes32(uint256(1));
        VM.expectRevert(D.WrongGrant.selector);
        this.indexedWithClock(c, clock, g, 583);
    }

    function testPreCutoverHasNoAssignments() public {
        D.Day memory day = sample();
        day.day--;
        bytes32 pin = expected(day);
        VM.expectRevert(D.WrongGrant.selector);
        this.bindIndex(day, pin);
        day.grants = new D.Grant[](0);
        this.bindIndex(day, expected(day));
        VM.expectRevert(D.WrongSlot.selector);
        this.attempt(day, D.VOTE, 287, 288, 0);
    }

    function attempt(D.Day memory day, uint8 role, uint64 slot, uint64 included, uint32 index) external view {
        D.verifyDuty(verifier, config(), day, enrollment.pins[day.day], role, slot, included, index, ID, ROOT, hex"");
    }

    function configure(D.Config memory c) external pure returns (bytes32) {
        return D.configPin(c);
    }

    function testOnlyReviewedDevnetProfile() public {
        D.Config memory c = config();
        c.suiteId = 2;
        VM.expectRevert(D.WrongConfig.selector);
        this.configure(c);
        c.suiteId = 1;
        c.domainVersion = 2;
        VM.expectRevert(D.WrongConfig.selector);
        this.configure(c);
        c.domainVersion = 1;
        c.networkId = 0xf2da16732d8b1807cf341522824d9942be9c3d21def66ac1ee79610191c7dedf;
        VM.expectRevert(D.WrongConfig.selector);
        this.configure(c);
    }

    function testRejectAssignmentToTwoRoles() public {
        D.Day memory day = sample();
        day.grants[0].keys[0] = day.grants[0].keys[1];
        bytes32 pin = expected(day);
        VM.expectRevert(D.WrongGrant.selector);
        this.bind(day, pin);
    }

    function testRejectMissingKeyAndWrongLength() public {
        D.Day memory day = sample();
        bytes32 pin = expected(day);
        day.grants[0].keys[2] = new bytes(40);
        VM.expectRevert(D.WrongGrant.selector);
        this.bind(day, pin);
        day.grants[0].keys[2] = new bytes(39);
        VM.expectRevert(D.WrongGrant.selector);
        this.bind(day, pin);
    }

    function testRejectWrongPinRosterAndKeyId() public {
        D.Day memory day = sample();
        bytes32 pin = expected(day);
        VM.expectRevert(D.WrongGrant.selector);
        this.bind(day, ROOT);
        day.rosterRoot = ID;
        bytes32 changed = expected(day);
        VM.expectRevert(D.WrongDay.selector);
        this.bind(day, changed);
        day.rosterRoot = ROOT;
        day.grants[0].keyId = ROOT;
        changed = expected(day);
        require(changed != pin);
        VM.expectRevert(D.WrongSigner.selector);
        this.bind(day, changed);
    }

    function testOneWindowAcrossDays() public {
        D.Day memory day = sample();
        this.bind(day, expected(day));
        day.day++;
        day.grants[0].firstSlot++;
        bytes32 pin = expected(day);
        VM.expectRevert(D.WrongGrant.selector);
        this.bind(day, pin);
        day.grants[0].firstSlot--;
        this.bind(day, expected(day));
    }

    function testRangeFitsLeafAndLastSlot() public {
        D.Day memory day = sample();
        day.grants[0].slotCount = 0;
        VM.expectRevert(D.WrongKeyRange.selector);
        this.bind(day, ROOT);
        day.grants[0].slotCount = (1 << 32) + 1;
        VM.expectRevert(D.WrongKeyRange.selector);
        this.bind(day, ROOT);
        day.grants[0].slotCount = 1 << 32;
        day.grants[0].firstSlot = type(uint64).max - (1 << 32) + 2;
        VM.expectRevert(D.WrongKeyRange.selector);
        this.bind(day, ROOT);
        day.grants[0].firstSlot--;
        this.bind(day, expected(day));
    }

    function testRoleAndInclusionWindow() public {
        D.Day memory day = sample();
        this.bind(day, expected(day));
        VM.expectRevert(D.WrongRole.selector);
        this.attempt(day, 0, 288, 288, 0);
        VM.expectRevert(D.WrongRole.selector);
        this.attempt(day, 4, 288, 288, 0);
        VM.expectRevert(D.WrongSlot.selector);
        this.attempt(day, D.VOTE, 287, 288, 0);
        VM.expectRevert(D.WrongSlot.selector);
        this.attempt(day, D.VOTE, 288, 288, 0);
        VM.expectRevert(D.WrongSlot.selector);
        this.attempt(day, D.VOTE, 575, 584, 0);
        VM.expectRevert(D.WrongSlot.selector);
        this.attempt(day, D.PROPOSAL, 288, 289, 0);
        VM.expectRevert(D.WrongSlot.selector);
        this.attempt(day, D.RANDAO, 288, 289, 0);
        VM.expectRevert(D.WrongSigner.selector);
        this.attempt(day, D.VOTE, 575, 583, 1);
        // Last eligible inclusion on the next day resolves the old key,
        // then the required raw signature check rejects the empty bytes.
        VM.expectRevert(NativeShs.WrongEncoding.selector);
        this.attempt(day, D.VOTE, 575, 583, 0);
    }

    function testNoLeafBeforeWindowOrAtExclusiveEnd() public {
        D.Day memory day = sample();
        day.grants[0].firstSlot = 289;
        day.grants[0].slotCount = 1;
        this.bind(day, expected(day));
        VM.expectRevert(D.WrongKeyRange.selector);
        this.attempt(day, D.PROPOSAL, 288, 288, 0);
        VM.expectRevert(NativeShs.WrongEncoding.selector);
        this.attempt(day, D.PROPOSAL, 289, 289, 0);
        VM.expectRevert(D.WrongKeyRange.selector);
        this.attempt(day, D.PROPOSAL, 290, 290, 0);
    }
}
