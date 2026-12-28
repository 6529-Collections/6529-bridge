// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {NativeHistory} from "../state/NativeHistory.sol";
import {StateFacts} from "../state/StateFacts.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";
import {TrialDuties} from "./TrialDuties.sol";
import {TrialFixture} from "./TrialDuties.t.sol";
import {ShsFixture} from "./ShsRelay.t.sol";
import {ShsLink} from "./ShsLink.sol";
import {NativeShs} from "./NativeShs.sol";

interface LinkVm {
    function expectRevert(bytes4 selector) external;
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function prank(address caller) external;
    function snapshotState() external returns (uint256);
    function revertToState(uint256 snapshot) external returns (bool);
}

contract ShsLinkTest {
    LinkVm constant vm = LinkVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    ShsLink private link;

    function setUp() public {
        TrialDuties d = TrialFixture.start();
        (Wire.Prior[4] memory start,,,) = ShsFixture.load();
        bytes32 pin = keccak256(abi.encode(keccak256("6529.ShsLink.v1"), d.prefix().plan(), d.manifest()));
        link = new ShsLink(d, pin, start[0]);
        require(link.latest().height == 264);
    }

    function fixture() private view returns (bytes[] memory data) {
        bytes memory raw = vm.readFileBinary("fixtures/r19/shs/links-01.abi");
        require(sha256(raw) == 0x4ab24372a4003e5a556eed38d92a0ddc57accfc7b3a0d9c6c208aaa58b56ebda);
        uint64[] memory starts;
        uint64[] memory epochs;
        (starts, epochs, data) = abi.decode(raw, (uint64[], uint64[], bytes[]));
        require(starts.length == 4 && epochs.length == 4 && data.length == 4);
        for (uint256 i; i < 4; ++i) {
            require(starts[i] == (i < 3 ? 264 : 296) && epochs[i] == (i < 3 ? 36 + i : 38));
        }
    }

    function testDirectOldFinalToShsAndNewRoot() external {
        bytes[] memory data = fixture();
        StateFacts facts = new StateFacts(link, link.bootstrap());
        (,,, bytes memory nic) = ShsFixture.load();
        bytes memory key = ShsFixture.nicKey();
        vm.expectRevert(StateFacts.WrongSnapshot.selector);
        facts.value(ShsFixture.E, key, nic);
        uint256 snapshot = vm.snapshotState();
        vm.prank(address(0x1001));
        require(link.advance(data[1]).blockRoot == ShsFixture.E);
        require(vm.revertToState(snapshot) && link.latest().height == 264);
        vm.prank(address(0x2002));
        FinalizedState memory e = link.advance(data[1]);
        require(e.height == 296 && e.epoch == 37 && e.blockRoot == ShsFixture.E);
        require(e.stateRoot == 0xb4032d07d2878f1003570d3f65ca0c61f768211494d97e4a863a3eede519a57c);
        require(e.verifierVersion == 3 && e.rule == 2 && e.rosterRoot == link.prefix().authorized(20747));
        (bool present, bytes memory value) = facts.value(e.blockRoot, key, nic);
        require(present && keccak256(value) == keccak256(abi.encodePacked(hex"07040001", int128(36), uint64(1))));
        vm.expectRevert(ShsLink.BadSequence.selector);
        link.advance(data[1]);
        vm.expectRevert(ShsLink.BadSequence.selector);
        link.advance(data[0]);
        // The successor at height 265 has a different number of siblings
        // than the required leaf at height 297 in the 304-leaf tree.
        ShsLink.Link memory stale = abi.decode(data[2], (ShsLink.Link));
        ShsLink.Link memory fresh = abi.decode(data[3], (ShsLink.Link));
        require(stale.paths[0].length == fresh.paths[0].length + 32);
        vm.expectRevert(NativeHistory.BadPath.selector);
        link.advance(data[2]);
        require(link.latest().blockRoot == ShsFixture.E);
        FinalizedState memory n = link.advance(data[3]);
        require(n.height == 304 && n.epoch == 38);
        vm.expectRevert(StateProof.WrongBlock.selector);
        facts.value(n.blockRoot, key, nic);
    }

    function testDifferentSkipLengthsUseNineSignedFrames() external {
        bytes[] memory data = fixture();
        for (uint64 i; i < 3; ++i) {
            uint256 snapshot = vm.snapshotState();
            ShsLink.Link memory p = abi.decode(data[i], (ShsLink.Link));
            uint64 e = i + 36;
            require(p.suffix.length == 9 && p.suffix[0].state.height == 8 * (e + 2));
            require(p.suffix[8].state.height == 8 * (e + 3));
            require(p.selected.state.height == e * 8 && p.parent.state.height == e * 8 + 15);
            require(link.advance(data[i]).height == e * 8);
            require(vm.revertToState(snapshot));
        }
    }

    function testNeedsOldAnchorCutoverAndTwoParentPaths() external {
        ShsLink.Link memory p = abi.decode(fixture()[1], (ShsLink.Link));
        for (uint256 i; i < 4; ++i) {
            bytes memory path = p.paths[i];
            path[path.length - 1] ^= hex"01";
            vm.expectRevert(NativeHistory.WrongHistory.selector);
            link.advance(abi.encode(p));
            path[path.length - 1] ^= hex"01";
        }
        p.middle = bytes32(uint256(1));
        vm.expectRevert(NativeHistory.WrongAncestor.selector);
        link.advance(abi.encode(p));
        require(link.latest().height == 264);
    }

    function testRequiresPhysicalLeafAndFullInclusionWindow() external {
        ShsLink.Link memory p = abi.decode(fixture()[1], (ShsLink.Link));
        require(p.suffix[0].vote.length == 0 && p.suffix[2].vote.length == 2264);
        p.suffix[2].vote[3] ^= hex"01";
        vm.expectRevert(NativeShs.WrongLeaf.selector);
        link.advance(abi.encode(p));
        p.suffix = new Wire.Frame[](1);
        vm.expectRevert(ShsLink.BadSequence.selector);
        link.advance(abi.encode(p));
        require(link.latest().height == 264);
    }
}
