// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeRelay} from "../native/NativeRelay.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {StateFacts} from "../state/StateFacts.sol";
import {BlsWindow} from "./BlsWindow.sol";
import {PrefixVm, PrefixFixture} from "./BlsWindow.t.sol";
import {NativeShs} from "./NativeShs.sol";
import {RotationDuties} from "./RotationDuties.sol";
import {RotationFixture} from "./RotationFixture.sol";
import {RegisteredFixture} from "./Registered.t.sol";
import {ShsFixture} from "./ShsRelay.t.sol";
import {RotationRelay, RotationParticipation} from "./RotationRelay.sol";
import {RotationRoster} from "./RotationRoster.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";

/// The signed suffix has full participation throughout epochs 70 to 73.
/// This separate arithmetic example distinguishes union from intersection.
contract RotationParticipationTest {
    mapping(uint64 => mapping(bytes32 => bool)) private seen;

    function testSparseWindowUsesRetainedKeyIds() public {
        bytes32[] memory current = new bytes32[](5);
        for (uint32 i; i < 5; ++i) {
            current[i] = bytes32(uint256(i < 2 ? i + 1 : i + 2));
        }
        seen[69][current[0]] = true; // Outside the window.
        seen[70][current[2]] = true; // Former index 3.
        seen[71][bytes32(uint256(3))] = true; // Removed key.
        seen[71][current[3]] = true; // Former index 4, old roster only.
        seen[72][current[2]] = true; // Same key, now index 2.
        seen[73][current[4]] = true; // Last included epoch.
        seen[74][current[1]] = true; // Too recent.
        require(RotationParticipation.mask(seen, current, 76, 70) == 0);
        require(RotationParticipation.mask(seen, current, 77, 70) == 28);
        require(RotationParticipation.mask(seen, current, 77, 71) == 0);
    }
}

/// Earlier histories provide controls for the new registration policy.
contract RotationRelayModeTest {
    // Trial 02 is registered for 64 slots. Its authentic registration
    // cannot establish coverage for the 288-slot rotation interval.
    function testShortGrantCannotAuthorizeFullDay() public {
        PrefixVm vm = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
        BlsWindow w = RegisteredFixture.window();
        (Wire.Prior[4] memory prior, bytes32[] memory peaks,,) = RegisteredFixture.load();
        bytes32 pin = keccak256(abi.encode(keccak256("6529.RotationReplay.v1"), w.plan()));
        RotationDuties.Setup memory setup;
        bytes memory init;
        (setup.grants, setup.heads, init) = RegisteredFixture.rows(w);
        RotationRelay relay = new RotationRelay(w, new NativeShs(init), new RotationRoster(), pin, prior, peaks);
        bytes memory data = vm.readFileBinary("fixtures/r19/shs/prefix-02.abi");
        (,, setup.entries,) =
            abi.decode(data, (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[]));
        data = vm.readFileBinary("fixtures/r19/shs/handover-02.abi");
        require(sha256(data) == 0x42fe1ee939200fe039e09a808228eb1c1b014ea0998c9af74b62bcb8b5c69c9f);
        (setup.rosterProof,) = abi.decode(data, (bytes, bytes));
        setup.registration = RegisteredFixture.registration();
        require(setup.grants.grants[0].slotCount == 64 && relay.latest().blockRoot == RegisteredFixture.AUTH);
        vm.expectRevert(RotationDuties.WrongRegistration.selector);
        relay.install(setup);
        require(relay.duties().roster(20747) == 0);
    }

    function testRejectExternalEnrollmentMode() public {
        PrefixVm vm = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
        BlsWindow w = PrefixFixture.startWindow(keccak256("external-assignment"));
        NativeShs verifier = new NativeShs(vm.readFileBinary("fixtures/r19/lean-xmss/init.bin"));
        RotationRoster lists = new RotationRoster();
        (Wire.Prior[4] memory prior, bytes32[] memory peaks,,) = ShsFixture.load();
        bytes32 pin = keccak256(abi.encode(keccak256("6529.RotationReplay.v1"), w.plan()));
        vm.expectRevert(RotationRelay.BadStart.selector);
        new RotationRelay(w, verifier, lists, pin, prior, peaks);
    }
}

/// Replays every trial block. Fixtures supply the evidence, never an
/// independently trusted second-day key assignment or finalized root.
contract RotationRelayTest {
    PrefixVm private constant VM = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    RotationRelay private relay;
    RotationDuties private duties;
    RotationRoster private lists;
    StateFacts private facts;

    function setUp() public {
        BlsWindow w = RotationFixture.window();
        NativeShs verifier = RotationFixture.verifier();
        lists = new RotationRoster();
        (Wire.Prior[4] memory prior, bytes32[] memory peaks) = RotationFixture.prior();
        bytes32 pin = 0x11f0ca0316fd848570d14d5a99391d048ae74f21879d0ab579cd4102800840f2;
        relay = new RotationRelay(w, verifier, lists, pin, prior, peaks);
        duties = relay.duties();
        facts = new StateFacts(relay, pin);
        require(relay.height() == 287 && relay.head() == RotationFixture.PARENT);
        require(relay.latest().blockRoot == RotationFixture.AUTH);
        require(relay.latest().height == 264 && relay.latest().verifierVersion == 4);
    }

    function _batch(Wire.Frame[] memory rows, uint64 first, uint64 last) private pure returns (bytes memory) {
        return ShsFixture.batch(rows, first - 288, last - 287);
    }

    function _to(Wire.Frame[] memory rows, uint64 last) private {
        uint64 first = relay.height() + 1;
        bytes memory evidence = _batch(rows, first, last);
        VM.prank(last / 8 % 2 == 0 ? address(0xa1) : address(0xb2));
        FinalizedState memory result = relay.advance(evidence);
        require(relay.height() == last && result.slot == result.height && result.verifierVersion == 4);
        require(result.height == (last / 8 - 2) * 8);
        require(result.blockRoot == relay.latest().blockRoot && result.blockRoot == relay.finality().finalized.root);
    }

    function testOnlyFinalizedRegistrationCanInstall() public {
        RotationDuties.Setup memory first = RotationFixture.day(20747);
        bytes32 root = relay.latest().blockRoot;
        bytes32 parent = relay.head();
        VM.expectRevert(RotationDuties.WrongController.selector);
        duties.install(root, parent, first);
        first.grants.day = 20748;
        VM.expectRevert(RotationRelay.WrongHandover.selector);
        relay.install(first);
        first.grants.day = 20747;
        first.registration[6] ^= 0x01;
        VM.expectRevert(StateProof.WrongBlock.selector);
        relay.install(first);
        first.registration[6] ^= 0x01;
        require(duties.roster(20747) == 0 && relay.latest().blockRoot == root);
        VM.prank(address(0xc3));
        relay.install(first);
        require(duties.roster(20747) == first.grants.rosterRoot && duties.roster(20748) == 0);
        VM.expectRevert(RotationRelay.WrongHandover.selector);
        relay.install(first);
    }

    function testNoLateBlsVoteAndNoOutOfOrderAdvance() public {
        (Wire.Frame[] memory rows,,) = RotationFixture.suffix();
        bytes memory start = _batch(rows, 288, 288);
        VM.expectRevert(RotationRelay.WrongHandover.selector);
        relay.advance(start);
        relay.install(RotationFixture.day(20747));
        rows[0].vote = hex"01";
        VM.expectRevert(RotationRelay.BadVote.selector);
        relay.advance(_batch(rows, 288, 288));
        VM.expectRevert(RotationRelay.WrongSuccessor.selector);
        relay.advance(_batch(rows, 289, 296));
        VM.prank(address(0xaa));
        relay.advance(start);
        bytes32 root = relay.head();
        VM.expectRevert(RotationRelay.WrongSuccessor.selector);
        relay.advance(start);
        VM.expectRevert(RotationRelay.NoAdvance.selector);
        relay.advance(_batch(rows, 289, 295));
        require(relay.height() == 288 && relay.head() == root && relay.participation(36) == 0);
        _to(rows, 296);
    }

    function _claim(uint64 checkpoint, bytes memory proof) private view {
        FinalizedState memory value = relay.latest();
        require(value.height == checkpoint && value.rule == (checkpoint < 576 ? 2 : 3));
        (bool present, bytes memory record) = facts.value(value.blockRoot, ShsFixture.nicKey(), proof);
        require(present && keccak256(record) == keccak256(abi.encodePacked(hex"07040001", int128(36), uint64(1))));
    }

    function _beforeRotation(Wire.Frame[] memory rows, RotationDuties.Setup memory second) private {
        for (uint64 end = 295; end <= 551; end += 8) {
            _to(rows, end);
            if (end == 319) {
                Ffg.Weights memory weights = lists.weights(duties.roster(20747));
                require(weights.w == 106500 && relay.participation(38) == 31);
                require(relay.finality().previousWeight == 88000 && Ffg.justified(88000, weights));
            }
        }
        require(relay.announced() == 0);
        rows[552 - 288].state.nextRosterHeight = 575;
        VM.expectRevert(RotationRelay.WrongHandover.selector);
        relay.advance(_batch(rows, 552, 559));
        rows[552 - 288].state.nextRosterHeight = 576;
        _to(rows, 559);
        require(relay.announced() == second.grants.rosterRoot);
        _to(rows, 567);
        require(relay.latest().height == 544);
        VM.expectRevert(RotationRelay.WrongHandover.selector);
        relay.install(second);
        _to(rows, 575);
        require(relay.latest().height == 552 && duties.roster(20748) == 0 && relay.finality().oldestEpoch == 70);
        require(relay.latest().blockRoot == 0x1b70cd0492d0277c8c4fd48302d5c11666d204e32695ec26191f3f84c786fcca);
        VM.expectRevert(RotationRelay.WrongHandover.selector);
        relay.advance(_batch(rows, 576, 576));
        second.entries[0].weight += 1;
        VM.expectRevert(NativeRoster.WrongRoster.selector);
        relay.install(second);
        second.entries[0].weight -= 1;
        VM.prank(address(0xd4));
        relay.install(second);
        require(duties.roster(20748) == second.grants.rosterRoot);
        VM.expectRevert(RotationRelay.WrongHandover.selector);
        relay.install(second);
    }

    function _cross(Wire.Frame[] memory rows) private {
        bytes32 older = duties.roster(20747);
        bytes32 newer = duties.roster(20748);
        bytes32[] memory oldIds = lists.ids(older);
        bytes32[] memory newIds = lists.ids(newer);
        require(oldIds.length == 6 && newIds.length == 5);
        for (uint32 i; i < newIds.length; ++i) {
            uint32 prior = i < 2 ? i : i + 1;
            require(oldIds[prior] == newIds[i]);
            require(lists.activeWeight(newer, i) == lists.activeWeight(older, prior) + (i == 0 ? 2500 : 0));
        }
        Wire.Frame memory incoming = rows[576 - 288];
        uint32 index = incoming.voter;
        require(incoming.vote.length == 2264 && !relay.seen(71, oldIds[index]));
        Ffg.State memory before = relay.finality();
        uint64 oldCredit = lists.activeWeight(older, index);
        uint256 bits = relay.participation(71);
        require(index == 3 && oldIds[index] == newIds[2] && oldCredit == 16500);
        require(lists.activeWeight(newer, index) == 17500 && lists.weights(newer).w == 90000);
        require(bits == 55 && before.currentWeight == 90000 && incoming.proposer == 0);
        incoming.vote[3] ^= 0x01;
        VM.expectRevert(NativeShs.WrongLeaf.selector);
        relay.advance(_batch(rows, 576, 576));
        incoming.vote[3] ^= 0x01;
        require(relay.height() == 575 && relay.participation(71) == bits && !relay.seen(71, oldIds[index]));
        _to(rows, 576);
        Ffg.State memory afterStep = relay.finality();
        require(afterStep.previousWeight == before.currentWeight + oldCredit && afterStep.currentWeight == 0);
        require(afterStep.oldestEpoch == 70 && relay.proposerMask(72) == 0);
        require(relay.seen(71, oldIds[index]) && !relay.seen(72, oldIds[index]));
        require(relay.participation(71) == (bits | (uint256(1) << index)) && relay.participation(72) == 0);
    }

    function _window(Wire.Frame[] memory rows) private view {
        bytes32[] memory oldIds = lists.ids(duties.roster(20747));
        bytes32[] memory newIds = lists.ids(duties.roster(20748));
        uint32 mask;
        for (uint64 duty = 560; duty <= 591; ++duty) {
            Wire.Frame memory inclusion = rows[duty + 1 - 288];
            if (inclusion.vote.length == 0) continue;
            bytes32 key = duty < 576 ? oldIds[inclusion.voter] : newIds[inclusion.voter];
            require(relay.seen(duty / 8, key));
            for (uint32 i; i < newIds.length; ++i) {
                if (key == newIds[i]) mask |= uint32(1) << i;
            }
        }
        for (uint64 epoch = 72; epoch < 77; ++epoch) {
            require(relay.proposerMask(epoch) == 0);
        }
        require(mask == 31 && relay.proposerMask(77) == mask && relay.finality().oldestEpoch == 70);
    }

    function testBothDaysAndOldVoteInNewBlock() public {
        (Wire.Frame[] memory rows, bytes memory oldProof, bytes memory newProof) = RotationFixture.suffix();
        require(rows.length == 329);
        uint256 votes;
        for (uint256 i; i < rows.length; ++i) {
            if (rows[i].vote.length != 0) ++votes;
        }
        require(votes == 240);
        relay.install(RotationFixture.day(20747));
        _beforeRotation(rows, RotationFixture.day(20748));
        _claim(552, oldProof);
        _cross(rows);
        _to(rows, 584);
        require(relay.participation(72) == 31 && relay.finality().previousWeight == 90000);
        _to(rows, 592);
        _to(rows, 600);
        _claim(584, newProof);
        bytes32 current = relay.latest().blockRoot;
        require(current == 0x6e322b897341a5a9ffe3e5231d942e5d12c824eb03d2c9fb0f819f03ff7ca11e);
        VM.expectRevert(StateProof.WrongBlock.selector);
        facts.value(current, ShsFixture.nicKey(), oldProof);
        _to(rows, 608);
        _to(rows, 616);
        _window(rows);
        require(relay.latest().height == 600 && relay.latest().rosterRoot == duties.roster(20748));
        require(relay.latest().blockRoot == 0xa0a2d3ed0e163d63b37b11aa5b242e67dee2d99234147ce6d0a3e90ad3c2d7a1);
        require(relay.head() == 0xb09b25d90b3dafe9a53db70d740f74474a8c9499989c3f2b8b1ae0c2c7455387);
    }
}
