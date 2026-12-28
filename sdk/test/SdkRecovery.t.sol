// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "../../test/r19/compact/CompactLink.sol";
import {RecoveryLink} from "../../test/r19/compact/RecoveryLink.sol";
import {StateFacts} from "../../test/r19/state/StateFacts.sol";

interface LocalRecoveryVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }

    function readFileBinary(string calldata path) external view returns (bytes memory);
    function getCode(string calldata artifact) external view returns (bytes memory);
    function prank(address sender) external;
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
}

contract SdkRecovery {
    LocalRecoveryVm private constant vm = LocalRecoveryVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant PREPARED = keccak256("Prepared(bytes32,uint32,bytes32,bytes32)");
    bytes32 private constant ADVANCED = keccak256("Advanced(bytes32,uint64,bytes32,uint64)");

    struct Pair {
        bytes query;
        bytes reply;
    }

    struct Demo {
        address instance;
        bytes32 pin;
        Pair[][] snapshots;
        bytes[3] calls;
        bytes32[3] events;
        bytes query;
        bytes answer;
    }

    function _deploy(string memory artifact, bytes memory arguments, bool scoped) private returns (address instance) {
        bytes memory init = bytes.concat(vm.getCode(artifact), arguments);
        require(block.chainid == 31337 && init.length <= 49152);
        // Synthetic CREATE at nonce zero. The SDK can derive the same address
        // before encoding the scope. No private key or special caller role.
        if (scoped) vm.prank(address(0x652903));
        assembly ("memory-safe") {
            instance := create(0, add(init, 32), mload(init))
        }
        require(instance.code.length != 0 && instance.code.length <= 24576);
    }

    function _snapshot(address instance, Pair[] memory pairs) private view {
        for (uint256 i; i < pairs.length; ++i) {
            (bool ok, bytes memory reply) = instance.staticcall(pairs[i].query);
            require(ok && keccak256(reply) == keccak256(pairs[i].reply));
        }
    }

    function _checkLogs(address instance, bytes32 expected, bool publish) private {
        LocalRecoveryVm.Log[] memory logs = vm.getRecordedLogs();
        uint256 matches;
        for (uint256 i; i < logs.length; ++i) {
            LocalRecoveryVm.Log memory item = logs[i];
            if (item.emitter != instance) continue;
            bytes32 topic = item.topics[0];
            if (topic != PREPARED && topic != ADVANCED) continue;
            require(topic == (publish ? ADVANCED : PREPARED));
            require(keccak256(abi.encode(item.topics, item.data)) == expected);
            ++matches;
        }
        require(matches == 1);
    }

    function _start() private returns (Demo memory demo, address instance) {
        demo = abi.decode(vm.readFileBinary("fixtures/sdk-recovery.abi"), (Demo));
        bytes memory data = vm.readFileBinary("fixtures/r19/compact/recovery/prooflive.abi");
        (CompactLink.Start memory start, CompactLink.Point memory point,) =
            abi.decode(data, (CompactLink.Start, CompactLink.Point, bytes));
        address helper = _deploy("LinkProofs.sol:LinkProofs", "", false);
        instance = _deploy("RecoveryLink.sol:RecoveryLink", abi.encode(demo.pin, start, point, helper), true);
        require(instance == demo.instance && demo.snapshots.length == 4);
    }

    function testSdkOnlyFinalPublication() external {
        (Demo memory demo, address instance) = _start();
        RecoveryLink link = RecoveryLink(instance);
        require(link.bootstrap() == demo.pin && link.latest().height == 0 && link.publishedThrough() == 20746);
        address reader = _deploy("StateFacts.sol:StateFacts", abi.encode(instance, demo.pin), false);
        require(bytes4(demo.query) == StateFacts.value.selector);
        for (uint256 i; i < 3; ++i) {
            require(demo.snapshots[i].length == 12);
            _snapshot(instance, demo.snapshots[i]);
            (bool early,) = reader.staticcall(demo.query);
            require(!early && link.latest().height == 0 && link.authorized(20748) == 0);
            vm.recordLogs();
            vm.prank(address(uint160(1001 + i)));
            (bool ok, bytes memory reply) = instance.call(demo.calls[i]);
            require(ok && (i < 2 ? reply.length == 0 : keccak256(reply) == keccak256(abi.encode(link.latest()))));
            _checkLogs(instance, demo.events[i], i == 2);
            (bool replayed,) = instance.call(demo.calls[i]);
            require(!replayed);
        }
        require(demo.snapshots[3].length == 12);
        _snapshot(instance, demo.snapshots[3]);
        require(link.latest().height == 576 && link.latest().epoch == 72 && link.publishedThrough() == 20748);
        (bool opened, bytes memory answer) = reader.staticcall(demo.query);
        require(opened && keccak256(answer) == keccak256(demo.answer));
    }

    function _relay(address instance, address sender, bytes memory data, bool expected) private {
        vm.prank(sender);
        (bool ok,) = instance.call(data);
        require(ok == expected);
    }

    function testSdkResumeAfterShorterPublication() external {
        (Demo memory demo, address instance) = _start();
        (bytes[3] memory calls, Pair[] memory changed, Pair[] memory resumed) =
            abi.decode(vm.readFileBinary("fixtures/sdk-resume.abi"), (bytes[3], Pair[], Pair[]));
        _relay(instance, address(1001), demo.calls[0], true);
        _relay(instance, address(1002), demo.calls[1], true);
        _snapshot(instance, demo.snapshots[2]);
        _relay(instance, address(1010), calls[0], true);
        _snapshot(instance, changed);
        require(RecoveryLink(instance).latest().height == 264);
        // Neither the old scope nor a fresh tag alone restores authority.
        _relay(instance, address(1003), demo.calls[2], false);
        _relay(instance, address(1011), calls[2], false);
        _snapshot(instance, changed);
        _relay(instance, address(1011), calls[1], true);
        _snapshot(instance, resumed);
        _relay(instance, address(1012), calls[2], true);
        _snapshot(instance, demo.snapshots[3]);
    }

    function testSdkClockOrigin() external {
        (address expected, bytes32 pin, Pair[] memory pairs) =
            abi.decode(vm.readFileBinary("fixtures/sdk-clock.abi"), (address, bytes32, Pair[]));
        CompactLink.Start memory start =
            abi.decode(vm.readFileBinary("fixtures/r19/native/clock.abi"), (CompactLink.Start));
        CompactLink.Point memory point;
        point.state = start.state;
        address helper = _deploy("ClockLink.sol:ClockOpenings", "", false);
        address instance = _deploy("RecoveryLink.sol:RecoveryClock", abi.encode(pin, start, point, helper), true);
        require(instance == expected && pairs.length == 9);
        _snapshot(instance, pairs);
    }
}
