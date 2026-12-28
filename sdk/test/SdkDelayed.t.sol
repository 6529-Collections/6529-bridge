// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "../../test/r19/compact/CompactLink.sol";
import {DelayedClock} from "../../test/r19/compact/DelayedClock.sol";
import {DelayOpenings} from "../../test/r19/compact/DelayOpenings.sol";
import {NativeRoster} from "../../test/r19/native/NativeRoster.sol";
import {FinalizedState, IStateBridge} from "../../test/r19/state/IStateBridge.sol";
import {NativeHistory, NativeHistoryReader} from "../../test/r19/state/NativeHistory.sol";
import {StateFacts} from "../../test/r19/state/StateFacts.sol";

interface DelayVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }

    function readFileBinary(string calldata path) external view returns (bytes memory);
    function getCode(string calldata artifact) external view returns (bytes memory);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
}

contract SdkDelayed {
    DelayVm private constant vm = DelayVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    struct Trial {
        bytes32 pin;
        FinalizedState genesis;
        FinalizedState selected;
        bytes advance;
        bytes32[3] logs;
        bytes ancestry;
        bytes query;
        bytes answer;
        bytes batch;
        bytes values;
        bytes[3] badReads;
        bytes[4] badUpdates;
    }

    function _deploy(string memory artifact, bytes memory arguments) private returns (address instance) {
        bytes memory init = bytes.concat(vm.getCode(artifact), arguments);
        require(block.chainid == 31337 && init.length <= 49152);
        assembly ("memory-safe") {
            instance := create(0, add(init, 32), mload(init))
        }
        require(instance.code.length != 0 && instance.code.length <= 24576);
    }

    function _start() private returns (Trial memory x, DelayedClock bridge) {
        x = abi.decode(vm.readFileBinary("fixtures/sdk-delayed.abi"), (Trial));
        (CompactLink.Start memory start, bytes memory evidence) =
            abi.decode(vm.readFileBinary("fixtures/r19/compact/delayed.abi"), (CompactLink.Start, bytes));
        require(keccak256(x.advance) == keccak256(abi.encodeCall(IStateBridge.advance, (evidence))));
        DelayOpenings helper = DelayOpenings(_deploy("DelayOpenings.sol:DelayOpenings", ""));
        bridge = DelayedClock(_deploy("DelayedClock.sol:DelayedClock", abi.encode(start, helper)));
        require(bridge.bootstrap() == x.pin && address(bridge.openings()) == address(helper));
        require(keccak256(abi.encode(bridge.latest())) == keccak256(abi.encode(x.genesis)));
        require(bridge.authorized(20746) == x.selected.rosterRoot && bridge.installed(20746) == 0);
    }

    function _refuse(DelayedClock bridge, bytes memory data, bytes4 reason) private {
        (bool ok, bytes memory reply) = address(bridge).call(data);
        require(!ok && bytes4(reply) == reason);
    }

    function testSdkDelayedEvidence() external {
        (Trial memory x, DelayedClock bridge) = _start();
        _refuse(bridge, x.badUpdates[0], NativeRoster.WrongRoster.selector);
        _refuse(bridge, x.badUpdates[1], NativeHistory.WrongHistory.selector);
        _refuse(bridge, x.badUpdates[2], NativeHistory.WrongHistory.selector);
        // Slot 720 shows the fifth vote after the transition. It can first
        // count toward T's justification at the next transition, slot 728.
        _refuse(bridge, x.badUpdates[3], DelayedClock.NoEndorsement.selector);
        require(bridge.installed(20746) == 0 && bridge.latest().blockRoot == x.genesis.blockRoot);
    }

    function _events(DelayedClock bridge, bytes32[3] memory expected) private {
        DelayVm.Log[] memory logs = vm.getRecordedLogs();
        uint256 seen;
        for (uint256 i; i < logs.length; ++i) {
            DelayVm.Log memory item = logs[i];
            if (item.emitter != address(bridge)) continue;
            require(keccak256(abi.encode(item.topics, item.data)) == expected[seen]);
            ++seen;
        }
        require(seen == 3);
    }

    function _answer(address reader, bytes memory query, bytes memory expected) private view {
        (bool ok, bytes memory reply) = reader.staticcall(query);
        require(ok && keccak256(reply) == keccak256(expected));
    }

    function _wrongRead(address reader, bytes memory query, bytes4 reason) private view {
        (bool ok, bytes memory reply) = reader.staticcall(query);
        require(!ok && bytes4(reply) == reason);
    }

    function testSdkDelayedPublication() external {
        (Trial memory x, DelayedClock bridge) = _start();
        address reader = _deploy("StateFacts.sol:StateFacts", abi.encode(bridge, x.pin));
        require(bytes4(x.query) == StateFacts.walletTdh.selector && bytes4(x.batch) == StateFacts.values.selector);
        _wrongRead(reader, x.query, StateFacts.WrongSnapshot.selector);
        vm.recordLogs();
        (bool ok, bytes memory reply) = address(bridge).call(x.advance);
        require(ok && keccak256(reply) == keccak256(abi.encode(x.selected)));
        _events(bridge, x.logs);
        require(keccak256(abi.encode(bridge.latest())) == keccak256(reply));
        require(x.selected.epoch == 86 && x.selected.height == 688 && bridge.installed(20746) == x.selected.rosterRoot);
        address history = _deploy("NativeHistory.sol:NativeHistoryReader", abi.encode(bridge, x.pin));
        require(bytes4(x.ancestry) == NativeHistoryReader.verify.selector);
        _answer(history, x.ancestry, abi.encode(true));
        _answer(reader, x.batch, x.values);
        _answer(reader, x.query, x.answer);
        _wrongRead(reader, x.badReads[0], StateFacts.WrongSnapshot.selector);
        _wrongRead(reader, x.badReads[1], StateFacts.NoWalletOpening.selector);
        _wrongRead(reader, x.badReads[2], StateFacts.NoWalletOpening.selector);
        _refuse(bridge, x.advance, DelayedClock.BadLink.selector);
    }
}
