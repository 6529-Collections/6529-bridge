// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "../../test/r19/compact/CompactLink.sol";
import {ClockLink, ClockOpenings} from "../../test/r19/compact/ClockLink.sol";
import {FinalizedState, IStateBridge} from "../../test/r19/state/IStateBridge.sol";
import {FixedFactBridge} from "../../test/r19/state/StateFactFixture.sol";
import {NativeHistoryReader} from "../../test/r19/state/NativeHistory.sol";

interface PairVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }

    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function getCode(string calldata artifact) external view returns (bytes memory);
    function readFileBinary(string calldata path) external view returns (bytes memory);
}

/// This comparison grants no authority to the fixed test state.
contract SdkClockPair {
    PairVm private constant vm = PairVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    struct Pair {
        bytes32 pin;
        FinalizedState earlier;
        FinalizedState current;
        bytes verify;
        bytes ancestry;
    }

    function testSdkHistoryAgreement() external {
        Pair[] memory cases = abi.decode(vm.readFileBinary("fixtures/sdk-pairs.abi"), (Pair[]));
        require(block.chainid == 31337 && cases.length == 7);
        for (uint256 i; i < cases.length; ++i) {
            Pair memory sample = cases[i];
            require(bytes4(sample.verify) == NativeHistoryReader.verify.selector);
            require(bytes4(sample.ancestry) == NativeHistoryReader.ancestry.selector);
            FixedFactBridge origin = new FixedFactBridge(sample.current, sample.pin);
            address reader = address(new NativeHistoryReader(origin, sample.pin));
            (bool checked, bytes memory yes) = reader.staticcall(sample.verify);
            require(checked && abi.decode(yes, (bool)));
            (bool opened, bytes memory root) = reader.staticcall(sample.ancestry);
            require(opened && abi.decode(root, (bytes32)) == sample.earlier.blockRoot);
            // Neither read is valid on a verifier holding only E.
            FixedFactBridge other = new FixedFactBridge(sample.earlier, sample.pin);
            address beforePublication = address(new NativeHistoryReader(other, sample.pin));
            (checked,) = beforePublication.staticcall(sample.verify);
            (opened,) = beforePublication.staticcall(sample.ancestry);
            require(!checked && !opened);
        }
    }

    struct Trial {
        bytes32 pin;
        FinalizedState genesis;
        FinalizedState target;
        bytes32 witness;
        bytes direct;
    }

    function _deploy(string memory artifact, bytes memory arguments) private returns (address instance) {
        bytes memory init = bytes.concat(vm.getCode(artifact), arguments);
        require(block.chainid == 31337 && init.length <= 49152);
        assembly ("memory-safe") {
            instance := create(0, add(init, 32), mload(init))
        }
        require(instance.code.length != 0 && instance.code.length <= 24576);
    }

    function _events(address instance, Trial memory trial) private {
        PairVm.Log[] memory logs = vm.getRecordedLogs();
        uint256 observed;
        uint256 published;
        FinalizedState memory e = trial.target;
        for (uint256 i; i < logs.length; ++i) {
            PairVm.Log memory item = logs[i];
            if (item.emitter != instance) continue;
            if (item.topics[0] == keccak256("Realized(uint64,bytes32,bytes32,bytes32)")) {
                require(uint256(item.topics[1]) == e.epoch && item.topics[2] == e.blockRoot);
                (, bytes32 witness) = abi.decode(item.data, (bytes32, bytes32));
                require(witness == trial.witness);
                ++observed;
            }
            if (item.topics[0] == keccak256("Advanced(bytes32,uint64,bytes32,uint64)")) {
                require(item.topics[1] == e.blockRoot && uint256(item.topics[2]) == e.height);
                require(keccak256(item.data) == keccak256(abi.encode(e.stateRoot, e.nativeTimeMs)));
                ++published;
            }
        }
        require(observed == 1 && published == 1);
    }

    function deployVerifier(bytes32 pin, bytes calldata direct) external returns (ClockLink bridge) {
        bytes memory archive = vm.readFileBinary("fixtures/r19/compact/operator.abi");
        (CompactLink.Start memory start, CompactLink.Point memory initial, bytes memory evidence,,,) =
            abi.decode(archive, (CompactLink.Start, CompactLink.Point, bytes, bytes, bytes, bytes));
        require(keccak256(direct) == keccak256(abi.encodeCall(IStateBridge.advance, (evidence))));
        ClockOpenings helper = ClockOpenings(_deploy("ClockLink.sol:ClockOpenings", ""));
        address instance = _deploy("ClockLink.sol:ClockLink", abi.encode(pin, start, initial, helper));
        bridge = ClockLink(instance);
        require(address(bridge.openings()) == address(helper) && bridge.bootstrap() == pin);
    }

    function testSdkClockPublication() external {
        Trial memory trial = abi.decode(vm.readFileBinary("fixtures/sdk-trial.abi"), (Trial));
        Pair[] memory cases = abi.decode(vm.readFileBinary("fixtures/sdk-pairs.abi"), (Pair[]));
        Pair memory pair = cases[cases.length - 1];
        require(pair.pin == trial.pin && pair.current.epoch == 7 && trial.target.epoch == 6);
        require(keccak256(abi.encode(pair.earlier)) == keccak256(abi.encode(trial.target)));
        require(pair.current.blockRoot != trial.target.blockRoot);
        ClockLink bridge = this.deployVerifier(trial.pin, trial.direct);
        address instance = address(bridge);
        require(keccak256(abi.encode(bridge.latest())) == keccak256(abi.encode(trial.genesis)));
        vm.recordLogs();
        (bool ok, bytes memory answer) = instance.call(trial.direct);
        require(ok && keccak256(answer) == keccak256(abi.encode(trial.target)));
        _events(instance, trial);
        require(keccak256(abi.encode(bridge.latest())) == keccak256(answer));
        address reader = address(new NativeHistoryReader(bridge, trial.pin));
        (ok,) = reader.staticcall(pair.verify);
        require(!ok);
        (ok,) = instance.call(trial.direct);
        require(!ok);
    }
}
