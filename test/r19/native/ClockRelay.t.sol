// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";
import {NativeRelay} from "./NativeRelay.sol";
import {ClockRelay} from "./ClockRelay.sol";
import {NativeEvidence} from "./NativeEvidence.sol";
import {NativeFfg} from "./NativeFfg.sol";

interface ClockVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function getCode(string calldata artifact) external view returns (bytes memory);
    function expectRevert(bytes4 selector) external;
}

/// Expose only the calendar and the pending-list checks to the tests.
contract ClockBounds is ClockRelay {
    constructor(bytes32 expected, Start memory start) ClockRelay(expected, start) {}

    function calendar(uint64 atSlot) external pure returns (uint32 rule, uint32 day, uint64 time, uint64 floor) {
        return (_version(atSlot), _day(atSlot), T0 + _slotMs() * atSlot, _floor(atSlot / 8));
    }

    function announcement(uint64 atSlot, StateFields calldata fields) external {
        _checkDay(fields, atSlot);
    }
}

contract ClockRelayTest {
    ClockVm private constant VM = ClockVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant PIN = 0xccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427;
    bytes32 private constant OLD_PIN = 0xe2d18d5e2b2183edc0231607414afcd6650ec87966c053ddc1eff25157ec4d8e;

    function initial() private view returns (NativeRelay.Start memory start) {
        bytes memory data = VM.readFileBinary("fixtures/r19/native/clock.abi");
        require(sha256(data) == 0x98ed14b03b372d8a3e9e5f01da491873d7b76551f86bee8441a49d435fc5db15);
        start = abi.decode(data, (NativeRelay.Start));
        require(keccak256(abi.encode(start)) == PIN);
    }

    function old() private view returns (NativeRelay.Start memory start) {
        start = abi.decode(VM.readFileBinary("fixtures/r19/native-votes.abi"), (NativeRelay.Start));
        require(keccak256(abi.encode(start)) == OLD_PIN);
    }

    // Keep the full verifier's creation bytecode outside the test runtime.
    function deploy(string memory artifact, bytes32 pin, NativeRelay.Start memory start) private returns (address a) {
        bytes memory init = bytes.concat(VM.getCode(artifact), abi.encode(pin, start));
        assembly ("memory-safe") { a := create(0, add(init, 32), mload(init)) }
    }

    function bounds() private returns (ClockBounds) {
        return ClockBounds(deploy("ClockRelay.t.sol:ClockBounds", PIN, initial()));
    }

    function testStockProfileOnly() external {
        NativeRelay.Start memory start = initial();
        ClockRelay relay = ClockRelay(deploy("ClockRelay.sol:ClockRelay", PIN, start));
        require(relay.bootstrap() == PIN && relay.head() == start.root && relay.network() == start.state.networkId);
        require(relay.authorized(20746) == start.state.rosterRoot && relay.authorized(20747) == 0);
        VM.expectRevert(NativeRelay.NoFinality.selector);
        relay.latest();

        require(deploy("ClockRelay.sol:ClockRelay", OLD_PIN, old()) == address(0));
        require(deploy("ClockRelay.sol:ClockRelay", OLD_PIN, start) == address(0));
        start.schedule[17] ^= bytes32(uint256(1));
        require(deploy("ClockRelay.sol:ClockRelay", keccak256(abi.encode(start)), start) == address(0));
        start.schedule[17] ^= bytes32(uint256(1));
        start.releaseSha256 ^= bytes32(uint256(1));
        require(deploy("ClockRelay.sol:ClockRelay", keccak256(abi.encode(start)), start) == address(0));
    }

    function testRuleCalendar() external {
        ClockBounds relay = bounds();
        for (uint32 i; i < 18; ++i) {
            uint64 first = uint64(i) * 2880;
            (uint32 rule, uint32 day, uint64 time,) = relay.calendar(first);
            require(rule == i + 1 && day == 20746 + i && time == uint64(day) * 86400000);
            (rule, day, time,) = relay.calendar(first + 2879);
            require(rule == i + 1 && day == 20746 + i && time == (uint64(day) + 1) * 86400000 - 30000);
            require(relay.schedule(i) != 0);
        }
        VM.expectRevert(NativeRelay.WrongBranch.selector);
        relay.calendar(51840);
    }

    function testRetentionAtRuleThree() external {
        ClockBounds relay = bounds();
        NativeFfg.State memory f;
        (,,, uint64 floor) = relay.calendar(5759);
        require(floor == 718);
        NativeFfg.retain(f, floor);
        // A larger window cannot restore epochs discarded under Rule 2.
        for (uint64 e = 720; e <= 726; ++e) {
            (,,, floor) = relay.calendar(e * 8);
            require(floor == e - 7);
            NativeFfg.retain(f, floor);
            require(f.oldestEpoch == (e == 726 ? 719 : 718));
            require((floor >= f.oldestEpoch) == (e >= 725));
        }
    }

    function testRosterFixAndDayBoundary() external {
        ClockBounds relay = bounds();
        StateFields memory f;
        relay.announcement(264, f);
        relay.announcement(2639, f);
        VM.expectRevert(NativeRelay.MissingTransition.selector);
        relay.announcement(2640, f);
        f.nextRosterRoot = keccak256("next");
        f.nextRosterHeight = 288;
        VM.expectRevert(NativeRelay.MissingTransition.selector);
        relay.announcement(2640, f);
        f.nextRosterHeight = 2880;
        VM.expectRevert(NativeRelay.MissingTransition.selector);
        relay.announcement(2639, f);
        relay.announcement(2640, f);
        relay.announcement(2879, f);
        require(relay.announced(20747) == f.nextRosterRoot && relay.authorized(20747) == 0);
        VM.expectRevert(NativeRelay.MissingTransition.selector);
        relay.announcement(2880, f);
        f.nextRosterRoot = keccak256("changed");
        VM.expectRevert(NativeRelay.MissingTransition.selector);
        relay.announcement(2879, f);
        f.nextRosterHeight = 5760;
        relay.announcement(5520, f);
        require(relay.announced(20748) == f.nextRosterRoot && relay.authorized(20748) == 0);
    }

    // A deliberately incomplete first frame. An accepted timestamp reaches
    // the unopened roster check. A wrong timestamp fails before that point.
    function checkTime(NativeRelay relay, StateFields memory fields, uint64 atSlot, uint64 ms, bytes4 refusal) private {
        NativeEvidence.Frame[] memory frames = new NativeEvidence.Frame[](1);
        frames[0].signedBlock = abi.encodePacked(new bytes(44), atSlot, new bytes(370));
        fields.height = 1;
        fields.epoch = atSlot / 8;
        fields.nativeTime = relay.T0() + atSlot * ms;
        frames[0].state = fields;
        VM.expectRevert(refusal);
        relay.relay(frames);
        require(relay.slot() == 0 && relay.height() == 0);
    }

    function testClockSeparation() external {
        NativeRelay.Start memory start = initial();
        NativeRelay stock = NativeRelay(deploy("ClockRelay.sol:ClockRelay", PIN, start));
        checkTime(stock, start.state, 1, 300000, NativeRelay.WrongBranch.selector);
        checkTime(stock, start.state, 1, 30000, NativeRelay.UnknownRoster.selector);
        start.state.ruleVersion = 2;
        start.state.ruleScheduleRoot = start.schedule[1];
        checkTime(stock, start.state, 2880, 30000, NativeRelay.UnknownRoster.selector);
        checkTime(stock, start.state, 2881, 30000, NativeRelay.WrongBranch.selector);
        start = old();
        NativeRelay legacy = NativeRelay(deploy("NativeRelay.sol:NativeRelay", OLD_PIN, start));
        checkTime(legacy, start.state, 1, 30000, NativeRelay.WrongBranch.selector);
        checkTime(legacy, start.state, 1, 300000, NativeRelay.UnknownRoster.selector);
    }
}
