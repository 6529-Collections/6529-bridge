// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {NativeHistory} from "../state/NativeHistory.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {StateFacts} from "../state/StateFacts.sol";
import {BlsWindow} from "./BlsWindow.sol";
import {PrefixVm} from "./BlsWindow.t.sol";
import {NativeShs} from "./NativeShs.sol";
import {RotationDuties} from "./RotationDuties.sol";
import {RotationFixture as Fixture} from "./RotationFixture.sol";
import {RotationLink} from "./RotationLink.sol";
import {RotationOpenings} from "./RotationOpenings.sol";
import {RotationRoster} from "./RotationRoster.sol";
import {ShsLink as Short} from "./ShsLink.sol";
import {ShsFixture} from "./ShsRelay.t.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";

interface LinkVm is PrefixVm {
    function expectEmit(bool, bool, bool, bool, address) external;
}

contract RotationLinkTest {
    LinkVm private constant VM = LinkVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant E552 = 0x1b70cd0492d0277c8c4fd48302d5c11666d204e32695ec26191f3f84c786fcca;
    bytes32 private constant E584 = 0x6e322b897341a5a9ffe3e5231d942e5d12c824eb03d2c9fb0f819f03ff7ca11e;
    bytes32 private constant E592 = 0xaa2fac8112cada8d997990239724882e66b7b6ed4b7eafe7bbecbe6de3d88adb;
    bytes32 private constant P575 = 0xf109427ffad0b44642c87cfba8397001ec23dd4fba16f802a770bc8e6b0f6196;
    bytes32 private constant B576 = 0x267168b54845cfed4e5a34d26d970189d3159c0029ac412401029efc024ed6c2;
    RotationLink private link;
    RotationRoster private lists;
    RotationDuties private duties;
    StateFacts private facts;

    function setUp() public {
        BlsWindow w = Fixture.window();
        RotationOpenings p = new RotationOpenings();
        lists = new RotationRoster();
        (Wire.Prior[4] memory prior,) = Fixture.prior();
        bytes32 pin = keccak256(
            abi.encode(keccak256("6529.RotationLink.v1"), w.plan(), address(lists).codehash, address(p).codehash)
        );
        link = new RotationLink(w, Fixture.verifier(), lists, p, pin, prior[0]);
        duties = link.duties();
        facts = new StateFacts(link, pin);
        require(
            link.latest().blockRoot == Fixture.AUTH && link.latest().height == 264 && link.latest().verifierVersion == 5
        );
        RotationDuties.Setup memory first = Fixture.day(20747);
        VM.prank(address(0x93));
        link.install(first);
        require(duties.roster(20747) == Fixture.FIRST && duties.roster(20748) == 0);
    }

    function _claim(bytes32 root, bytes memory opening) private view {
        (bool present, bytes memory record) = facts.value(root, ShsFixture.nicKey(), opening);
        require(present && keccak256(record) == keccak256(abi.encodePacked(hex"07040001", int128(36), uint64(1))));
    }

    function _endorsed(bytes32 root, bytes32 target, uint64 support, uint64 voters) private {
        VM.expectEmit(true, true, false, true, address(link));
        emit RotationLink.Endorsed(root, target, support, voters);
    }

    function testSameProofSecondRelayAndLateCredit() public {
        bytes[] memory paths = Fixture.links();
        (, bytes memory older, bytes memory newer) = Fixture.suffix();
        bytes memory callData = abi.encodeCall(link.advance, (paths[0]));
        VM.prank(address(0xa1));
        (bool ok,) = address(link).call{gas: 120000}(callData);
        require(!ok && link.latest().blockRoot == Fixture.AUTH);
        VM.expectEmit(true, true, false, true, address(link));
        emit RotationLink.Qualified(P575, E552);
        _endorsed(E552, 0x699440969480167ff28d094545253d9524b0f17776dc243ab26af8656576aeb4, 89000, 90000);
        VM.prank(address(0xb2));
        bytes memory value;
        (ok, value) = address(link).call(callData);
        require(ok && abi.decode(value, (FinalizedState)).blockRoot == E552);
        require(link.latest().blockRoot == E552 && link.transition() == 0 && duties.roster(20748) == 0);
        _claim(E552, older);
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.advance(paths[0]);

        VM.expectEmit(true, true, false, true, address(link));
        emit RotationLink.Carried(575, 3, 90000, 106500);
        _endorsed(E584, 0xa0a2d3ed0e163d63b37b11aa5b242e67dee2d99234147ce6d0a3e90ad3c2d7a1, 73500, 73500);
        VM.prank(address(0xc3));
        require(link.advance(paths[1]).blockRoot == E584 && link.transition() == B576);
        bytes32 afterRoot = duties.roster(20748);
        require(lists.ids(Fixture.FIRST)[3] == lists.ids(afterRoot)[2]);
        require(lists.activeWeight(Fixture.FIRST, 3) == 16500 && lists.activeWeight(afterRoot, 3) == 17500);
        require(lists.weights(afterRoot).w == 90000 && lists.ids(afterRoot).length == 5);
        _claim(E584, newer);
        VM.expectRevert(StateProof.WrongBlock.selector);
        facts.value(E584, ShsFixture.nicKey(), older);
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.advance(paths[1]);

        _endorsed(E592, 0xa33588e9f45f46fb7b49e1a44ca0b146633d632e0271ec127f0aa2b8ef9cc78a, 73500, 71500);
        VM.prank(address(0xa1));
        FinalizedState memory end = link.advance(paths[2]);
        require(end.blockRoot == E592 && end.height == 592 && end.epoch == 74 && end.rosterRoot == afterRoot);
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.advance(paths[2]);
    }

    function decodeCarry(bytes calldata evidence) external pure returns (RotationLink.Carry memory) {
        return abi.decode(evidence[1:], (RotationLink.Carry));
    }

    function decodeLink(bytes calldata evidence) external pure returns (Short.Link memory) {
        return abi.decode(evidence[1:], (Short.Link));
    }

    function _stillOld() private view {
        require(
            link.latest().blockRoot == E552 && duties.roster(20748) == 0 && duties.manifest(20748) == 0
                && link.transition() == 0
        );
    }

    function testFixBeforeNewRosterAndPermissionlessRetry() public {
        bytes[] memory paths = Fixture.links();
        RotationLink.Carry memory carry = this.decodeCarry(paths[1]);
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.advance(paths[1]);
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.install(carry.assignment);
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.rotate(carry);
        require(link.advance(paths[0]).blockRoot == E552);
        Short.Link memory first = this.decodeLink(paths[0]);
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.qualify(first);
        carry.parent ^= bytes32(uint256(1));
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.advance(bytes.concat(hex"02", abi.encode(carry)));
        carry.parent = P575;
        carry.assignment.entries[0].weight += 1;
        VM.expectRevert(NativeRoster.WrongRoster.selector);
        link.advance(bytes.concat(hex"02", abi.encode(carry)));
        carry.assignment.entries[0].weight -= 1;
        _stillOld();
        carry.assignment.registration[6] ^= 0x01;
        VM.expectRevert(StateProof.WrongBlock.selector);
        link.advance(bytes.concat(hex"02", abi.encode(carry)));
        carry.assignment.registration[6] ^= 0x01;
        require(carry.first.vote.length == 2264 && carry.first.voter == 3);
        carry.first.vote[3] ^= 0x01;
        VM.expectRevert(NativeShs.WrongLeaf.selector);
        link.advance(bytes.concat(hex"02", abi.encode(carry)));
        _stillOld();
        carry.first.vote[3] ^= 0x01;
        carry.next.paths[1][166] ^= 0x01;
        VM.expectRevert(NativeHistory.BadWitness.selector);
        link.advance(bytes.concat(hex"02", abi.encode(carry)));
        _stillOld();
        carry.next.paths[1][166] ^= 0x01;
        carry.next.paths[1][167] ^= 0x01;
        VM.expectRevert(NativeHistory.WrongHistory.selector);
        link.advance(bytes.concat(hex"02", abi.encode(carry)));
        _stillOld();
        VM.prank(address(0x317));
        require(link.advance(paths[1]).blockRoot == E584 && link.transition() == B576);
    }

    function testNoOmittedOldBlockAndNoMixedRetainedEvidence() public {
        bytes[] memory paths = Fixture.links();
        Short.Link memory first = this.decodeLink(paths[0]);
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.process(first);
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.qualify(first);
        require(first.suffix.length == 8);
        first.suffix = new Wire.Frame[](7);
        VM.expectRevert(RotationLink.BadSequence.selector);
        link.advance(bytes.concat(hex"01", abi.encode(first)));
        require(link.latest().blockRoot == Fixture.AUTH);
        require(link.advance(paths[0]).blockRoot == E552);
        require(link.advance(paths[1]).blockRoot == E584);
        Short.Link memory last = this.decodeLink(paths[2]);
        require(last.proofs.length == 10);
        last.proofs[6] = last.proofs[7];
        VM.expectRevert(StateProof.WrongKey.selector);
        link.advance(bytes.concat(hex"03", abi.encode(last)));
        require(link.latest().blockRoot == E584);
        require(link.advance(paths[2]).blockRoot == E592);
    }
}
