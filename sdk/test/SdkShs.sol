// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IStateBridge} from "../../test/r19/state/IStateBridge.sol";
import {StateFacts} from "../../test/r19/state/StateFacts.sol";

interface SdkShsVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }

    function readFileBinary(string calldata file) external view returns (bytes memory);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function prank(address sender) external;
}

/// Calldata and expected replies from the same SDK that checks the in-memory receipt.
abstract contract SdkShs {
    SdkShsVm internal constant vm = SdkShsVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    struct Sample {
        bytes32 pin;
        bytes32 startHash;
        bytes32 endHash;
        bytes32 eventHash;
        address operator;
        bytes update;
        bytes query;
        bytes reply;
    }

    function _advance(IStateBridge bridge, Sample memory sample) internal returns (uint256) {
        require(bridge.bootstrap() == sample.pin && keccak256(abi.encode(bridge.latest())) == sample.startHash);
        require(bytes4(sample.update) == IStateBridge.advance.selector);
        vm.recordLogs();
        vm.prank(sample.operator);
        (bool advanced, bytes memory result) = address(bridge).call(sample.update);
        SdkShsVm.Log[] memory logs = vm.getRecordedLogs();
        require(advanced && keccak256(result) == sample.endHash);
        require(keccak256(abi.encode(bridge.latest())) == sample.endHash);
        SdkShsVm.Log memory last = logs[logs.length - 1];
        require(last.emitter == address(bridge) && keccak256(abi.encode(last.topics, last.data)) == sample.eventHash);
        return logs.length;
    }

    function _claim(StateFacts facts, Sample memory sample) internal view {
        (bool opened, bytes memory reply) = address(facts).staticcall(sample.query);
        require(opened && keccak256(reply) == keccak256(sample.reply));
        (bool member, bytes memory value) = abi.decode(reply, (bool, bytes));
        require(member && keccak256(value) == keccak256(abi.encodePacked(hex"07040001", int128(36), uint64(1))));
    }

    function _refuseReplay(IStateBridge bridge, Sample memory sample) internal {
        (bool replayed,) = address(bridge).call(sample.update);
        require(!replayed && keccak256(abi.encode(bridge.latest())) == sample.endHash);
    }
}
