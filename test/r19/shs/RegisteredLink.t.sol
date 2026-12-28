// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {NativeHistory} from "../state/NativeHistory.sol";
import {StateFacts} from "../state/StateFacts.sol";
import {RegisteredFixture as Fixture} from "./Registered.t.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";
import {TrialDuties} from "./TrialDuties.sol";
import {ShsFixture} from "./ShsRelay.t.sol";
import {ShsLink} from "./ShsLink.sol";

interface RegisteredLinkVm {
    function expectRevert(bytes4 selector) external;
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function prank(address caller) external;
    function snapshotState() external returns (uint256);
    function revertToState(uint256 snapshot) external returns (bool);
    function expectEmit(bool indexed1, bool indexed2, bool indexed3, bool data, address emitter) external;
}

/// Trial 02 uses the new grant only after finalization by the old set.
contract RegisteredLinkTest {
    RegisteredLinkVm constant vm = RegisteredLinkVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    ShsLink private bridge;

    event Endorsed(bytes32 indexed selected, bytes32 indexed target, uint64 support, uint64 endorsing);

    function setUp() public {
        TrialDuties d = Fixture.enroll(Fixture.window());
        (Wire.Prior[4] memory prior,,,) = Fixture.load();
        bytes32 pin = keccak256(abi.encode(keccak256("6529.ShsLink.v1"), d.prefix().plan(), d.manifest()));
        bridge = new ShsLink(d, pin, prior[0]);
        require(bridge.latest().blockRoot == Fixture.AUTH && bridge.prefix().grantPin() == 0);
        require(bridge.roster() == Fixture.ROSTER && bridge.manifest() == Fixture.MANIFEST);
    }

    function _cases() private view returns (bytes[] memory data) {
        bytes memory body = vm.readFileBinary("fixtures/r19/shs/links-02.abi");
        require(sha256(body) == 0x0978c9d2631d01d9b6c37cff341f33af59b82d08bba7ad8eb4941c579b0647bd);
        uint64[] memory starts;
        uint64[] memory ends;
        (starts, ends, data) = abi.decode(body, (uint64[], uint64[], bytes[]));
        require(starts.length == 4 && ends.length == 4 && data.length == 4);
        for (uint256 i; i < 4; ++i) {
            require(starts[i] == (i < 3 ? 264 : 296) && ends[i] == (i < 3 ? 36 + i : 38));
        }
    }

    function testHandoverWithOneMissingDutyAndReplacementSender() external {
        bytes[] memory data = _cases();
        ShsLink.Link memory item = abi.decode(data[1], (ShsLink.Link));
        require(item.suffix.length == 9 && item.suffix[0].state.height == 312 && item.suffix[8].state.height == 320);
        require(item.suffix[0].vote.length == 0 && bridge.prefix().activeWeight(20747, 5) == 17500);
        StateFacts reader = new StateFacts(bridge, bridge.bootstrap());
        (,,, bytes memory proof) = Fixture.load();
        bytes memory key = ShsFixture.nicKey();
        vm.expectRevert(StateFacts.WrongSnapshot.selector);
        reader.value(Fixture.E, key, proof);
        uint256 id = vm.snapshotState();
        vm.prank(address(0x1111));
        require(bridge.advance(data[1]).blockRoot == Fixture.E);
        require(vm.revertToState(id) && bridge.latest().blockRoot == Fixture.AUTH);
        // Both weights are those at the epoch boundary. A vote arriving at
        // height 320 can no longer contribute to the 87,500 at height 319.
        vm.expectEmit(true, true, false, true, address(bridge));
        emit Endorsed(Fixture.E, Fixture.T, 89000, 87500);
        vm.prank(address(0x2222));
        FinalizedState memory f = bridge.advance(data[1]);
        require(f.height == 296 && f.network == bridge.network() && f.blockRoot == Fixture.E && f.rule == 2);
        require(f.stateRoot == 0xda5889896c91a68e67c20ef901ed6ad16884738c9d52b75815439f43ed455a59);
        (bool member, bytes memory value) = reader.value(f.blockRoot, key, proof);
        require(member && keccak256(value) == keccak256(abi.encodePacked(hex"07040001", int128(36), uint64(1))));
        vm.expectRevert(ShsLink.BadSequence.selector);
        bridge.advance(data[1]);
        vm.expectRevert(NativeHistory.BadPath.selector);
        bridge.advance(data[2]);
        require(bridge.latest().blockRoot == Fixture.E);
        FinalizedState memory next = bridge.advance(data[3]);
        require(next.height == 304 && next.epoch == 38);
        vm.expectRevert(StateProof.WrongBlock.selector);
        reader.value(next.blockRoot, key, proof);
    }

    function testDirectTargetsMatchNativeHistory() external {
        bytes[] memory rows = _cases();
        bytes32[3] memory expected = [
            bytes32(0x9b6cd3c2df853773f10716b352b05cc4c9e36226e73d939fe1135eb572b01661),
            Fixture.E,
            bytes32(0x1b3cf88b9557e6d2f32b42eca628583a077d0bc39fd7ad55ab9721fd9de7080a)
        ];
        for (uint256 i; i < 3; ++i) {
            uint256 id = vm.snapshotState();
            FinalizedState memory result = bridge.advance(rows[i]);
            require(result.blockRoot == expected[i] && result.epoch == 36 + i && result.height == 288 + 8 * i);
            require(vm.revertToState(id));
        }
    }

    function testExternalEnrollmentHistoryCannotContinueThisNativeRoot() external {
        bytes memory earlier = vm.readFileBinary("fixtures/r19/shs/links-01.abi");
        (,, bytes[] memory data) = abi.decode(earlier, (uint64[], uint64[], bytes[]));
        vm.expectRevert(ShsLink.BadSequence.selector);
        bridge.advance(data[1]);
        require(bridge.latest().blockRoot == Fixture.AUTH);
    }
}
