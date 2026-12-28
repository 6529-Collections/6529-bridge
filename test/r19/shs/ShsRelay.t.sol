// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState} from "../state/IStateBridge.sol";
import {StateFacts} from "../state/StateFacts.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {PrefixVm} from "./BlsWindow.t.sol";
import {TrialFixture} from "./TrialDuties.t.sol";
import {TrialDuties} from "./TrialDuties.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";
import {NativeShs} from "./NativeShs.sol";
import {ShsRelay} from "./ShsRelay.sol";

library ShsFixture {
    PrefixVm constant VM = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 internal constant E = 0x8f4a289efc906b57c289f57b8f98c0ddc71354c77a955c1415186a00d080c6d0;
    bytes32 internal constant T = 0xceaaa0ede21c5ee9c58343b997506525c5b8223c3e34f4be073c98c36e7c9156;

    function load() internal view returns (Wire.Prior[4] memory, bytes32[] memory, Wire.Frame[] memory, bytes memory) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/suffix-01.abi");
        require(sha256(data) == 0xbc0ad9dabad3245bfc006f857675b1043c48089df955cc426dbc565104bc019c);
        return abi.decode(data, (Wire.Prior[4], bytes32[], Wire.Frame[], bytes));
    }

    function start() internal returns (ShsRelay) {
        TrialDuties d = TrialFixture.start();
        (Wire.Prior[4] memory prior, bytes32[] memory peaks,,) = load();
        bytes32 pin = keccak256(abi.encode(keccak256("6529.ShsReplay.v1"), d.prefix().plan(), TrialFixture.MANIFEST));
        return new ShsRelay(d, pin, prior, peaks);
    }

    function batch(Wire.Frame[] memory all, uint256 first, uint256 end) internal pure returns (bytes memory) {
        Wire.Frame[] memory part = new Wire.Frame[](end - first);
        for (uint256 i; i < part.length; ++i) {
            part[i] = all[first + i];
        }
        return abi.encode(part);
    }

    function nicKey() internal pure returns (bytes memory) {
        bytes32 id = keccak256(
            abi.encode(keccak256("6529.DerivedId.v1"), bytes32("6529-shs-nic-v01"), uint32(0), uint16(0x0101))
        );
        return abi.encodePacked(hex"070401", id, hex"02", bytes32(0));
    }
}

contract ShsRelayTest {
    PrefixVm constant vm = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    ShsRelay private relay;
    StateFacts private facts;

    function setUp() public {
        relay = ShsFixture.start();
        facts = new StateFacts(relay, relay.bootstrap());
    }

    function testOnlyRealizedStateWithAnAbsentVoter() public {
        (,, Wire.Frame[] memory rows, bytes memory nic) = ShsFixture.load();
        require(relay.latest().height == 264 && relay.height() == 287 && rows.length == 41);
        vm.prank(address(0xa1));
        FinalizedState memory a = relay.advance(ShsFixture.batch(rows, 0, 9));
        require(a.height == 280 && relay.head() == ShsFixture.E);
        bytes memory key = ShsFixture.nicKey();
        vm.expectRevert(StateFacts.WrongSnapshot.selector);
        facts.value(ShsFixture.E, key, nic);
        vm.prank(address(0xb2));
        FinalizedState memory b = relay.advance(ShsFixture.batch(rows, 9, 17));
        require(b.height == 288 && b.rule == 2);
        bytes memory delivery = ShsFixture.batch(rows, 17, 25);
        vm.prank(address(0xc3));
        FinalizedState memory e = relay.advance(delivery);
        require(e.blockRoot == ShsFixture.E && e.epoch == 37 && e.slot == 296 && e.height == 296);
        require(e.stateRoot == 0xb4032d07d2878f1003570d3f65ca0c61f768211494d97e4a863a3eede519a57c);
        require(relay.head() == ShsFixture.T && relay.participation(38) == 55);
        Ffg.State memory f = relay.finality();
        require(f.previousWeight == 96749 && f.current.epoch == 38 && f.finalized.epoch == 37);
        Ffg.Weights memory day = relay.prefix().weights(20747);
        require(day.w == 113464 && day.x == day.w && day.f == 0 && Ffg.justified(f.previousWeight, day));
        require(relay.prefix().activeWeight(20747, 3) == 16715);
        (bool present, bytes memory record) = facts.value(e.blockRoot, key, nic);
        require(present && keccak256(record) == keccak256(abi.encodePacked(hex"07040001", int128(36), uint64(1))));
        vm.expectRevert(ShsRelay.WrongSuccessor.selector);
        relay.advance(delivery);
        vm.prank(address(0xd4));
        relay.advance(ShsFixture.batch(rows, 25, 33));
        FinalizedState memory t = relay.advance(ShsFixture.batch(rows, 33, 41));
        require(t.height == 312 && t.blockRoot == ShsFixture.T && relay.height() == 328);
        vm.expectRevert(StateProof.WrongBlock.selector);
        facts.value(t.blockRoot, key, nic);
    }

    function testOutOfOrderAndNoProgressRollback() public {
        (,, Wire.Frame[] memory rows,) = ShsFixture.load();
        vm.expectRevert(ShsRelay.WrongSuccessor.selector);
        relay.advance(ShsFixture.batch(rows, 1, 3));
        relay.advance(ShsFixture.batch(rows, 0, 1));
        vm.expectRevert(ShsRelay.NoAdvance.selector);
        relay.advance(ShsFixture.batch(rows, 1, 8));
        require(relay.height() == 288 && relay.participation(36) == 0);
        relay.advance(ShsFixture.batch(rows, 1, 9));
        require(relay.latest().height == 280);
    }

    function testPinnedBranchAndDuties() public {
        (,, Wire.Frame[] memory rows,) = ShsFixture.load();
        rows[2].vote[3] ^= 0x01;
        vm.expectRevert(NativeShs.WrongLeaf.selector);
        relay.advance(ShsFixture.batch(rows, 0, 3));
        rows[2].vote[3] ^= 0x01;
        rows[0].state.txHistoryAcc = 0;
        vm.expectRevert(ShsRelay.WrongSuccessor.selector);
        relay.advance(ShsFixture.batch(rows, 0, 1));
        (,, rows,) = ShsFixture.load();
        rows[0].opening ^= bytes32(uint256(1));
        vm.expectRevert(TrialDuties.BadReveal.selector);
        relay.advance(ShsFixture.batch(rows, 0, 1));
        (,, rows,) = ShsFixture.load();
        rows[4].finality = rows[3].finality;
        vm.expectRevert(StateProof.WrongBlock.selector);
        relay.advance(ShsFixture.batch(rows, 0, 5));
        require(relay.height() == 287 && relay.latest().height == 264 && relay.participation(36) == 0);
    }
}
