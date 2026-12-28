// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {FixedFactBridge} from "../../test/r19/state/StateFactFixture.sol";
import {StateFacts} from "../../test/r19/state/StateFacts.sol";
import {EarlierFacts} from "../../test/r19/state/EarlierFacts.sol";
import {PackedFacts} from "../../test/r19/state/PackedFacts.sol";
import {NativeHistoryReader} from "../../test/r19/state/NativeHistory.sol";
import {NativeTransactionReader} from "../../test/r19/state/NativeTransaction.sol";
import {CategoryRepGate} from "../../test/r19/state/Examples.sol";
import {StateFactLink} from "../../test/r19/state/StateFactLink.sol";
import {CompactLink} from "../../test/r19/compact/CompactLink.sol";

interface SdkVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function warp(uint256 timestamp) external;
    function prank(address caller) external;
}

abstract contract SdkCalls {
    SdkVm internal constant vm = SdkVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    struct Example {
        uint8 reader;
        bytes data;
        bytes expected;
    }

    error WrongReply(uint256 index);

    function checkReplies(address[6] memory targets, Example[] memory examples) internal view {
        for (uint256 i; i < examples.length; ++i) {
            Example memory example = examples[i];
            (bool ok, bytes memory payload) = targets[example.reader].staticcall(example.data);
            if (!ok || keccak256(payload) != keccak256(example.expected)) revert WrongReply(i);
        }
    }
}

/// Test only the consumer boundary. Both endpoints here are fixed inputs.
contract SdkInterop is SdkCalls {
    function testSdkBatch() external {
        (FinalizedState memory state, FinalizedState memory detached, bytes32 pin, Example[] memory examples) =
            abi.decode(vm.readFileBinary("fixtures/calls.abi"), (FinalizedState, FinalizedState, bytes32, Example[]));
        FixedFactBridge source = new FixedFactBridge(state, pin);
        StateFacts facts = new StateFacts(source, pin);
        address[6] memory targets = [
            address(facts),
            address(new EarlierFacts(source, pin)),
            address(new PackedFacts(facts)),
            address(new NativeTransactionReader(source, pin)),
            address(new NativeHistoryReader(source, pin)),
            address(new StateFacts(new FixedFactBridge(detached, pin), pin))
        ];
        require(examples.length == 28);
        checkReplies(targets, examples);
    }
}

/// Execute the SDK payload against the pinned local verifier, then reuse the accepted state.
contract SdkInteropLive is SdkCalls {
    function testSdkArtGate() external {
        (
            FinalizedState memory target,
            address wallet,
            bytes32 principal,
            bytes32 category,
            bytes memory data,
            Example[] memory examples
        ) = abi.decode(
            vm.readFileBinary("fixtures/admission.abi"), (FinalizedState, address, bytes32, bytes32, bytes, Example[])
        );
        (CompactLink bridge,) = StateFactLink.bootstrapLive();
        StateFacts reader = new StateFacts(bridge, StateFactLink.LIVE_PIN);
        CategoryRepGate gate = new CategoryRepGate(bridge, StateFactLink.LIVE_PIN, reader, category, 17, 7_200_000);
        require(bridge.latest().height == 1743 && bytes4(data) == gate.advanceAndEnter.selector);
        vm.warp(target.nativeTimeMs / 1000);
        vm.prank(wallet);
        (bool ok, bytes memory reply) = address(gate).call(data);
        require(ok && abi.decode(reply, (bytes32)) == principal && gate.enteredBy(principal) == wallet);
        require(target.height == 1855 && keccak256(abi.encode(bridge.latest())) == keccak256(abi.encode(target)));
        address[6] memory targets;
        targets[0] = address(reader);
        targets[2] = address(new PackedFacts(reader));
        require(examples.length == 20);
        checkReplies(targets, examples);
    }
}
