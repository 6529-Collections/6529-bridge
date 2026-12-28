// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../src/r19/StateProof.sol";
import {CompactLink} from "../../test/r19/compact/CompactLink.sol";
import {DelayedClock} from "../../test/r19/compact/DelayedClock.sol";
import {DelayOpenings} from "../../test/r19/compact/DelayOpenings.sol";
import {NativeRoster} from "../../test/r19/native/NativeRoster.sol";
import {FinalizedState, IStateBridge} from "../../test/r19/state/IStateBridge.sol";
import {StateFacts} from "../../test/r19/state/StateFacts.sol";
import {NativeHistoryReader} from "../../test/r19/state/NativeHistory.sol";
import {FactConsumer, WalletTdhMint} from "../../test/r19/state/Examples.sol";

interface HandoverVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }

    function getCode(string calldata artifact) external view returns (bytes memory);
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function prank(address sender) external;
    function warp(uint256 timestamp) external;
}

contract SdkHandover {
    HandoverVm private constant vm = HandoverVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    address private constant FIRST = address(1001);
    address private constant BACKUP = address(1002);

    struct Sample {
        FinalizedState state;
        uint64 includedAt;
        bytes advance;
        bytes ancestry;
        bytes query;
        bytes answer;
        bytes mint;
    }

    struct Trial {
        bytes32 pin;
        address wallet;
        bytes32 rule;
        uint64 minimum;
        uint64 age;
        uint32 lag;
        Sample[3] samples;
        bytes wrongRoster;
        bytes wrongState;
    }

    DelayedClock private bridge;
    StateFacts private facts;
    NativeHistoryReader private history;
    WalletTdhMint private app;

    function _deploy(string memory artifact, bytes memory arguments) private returns (address instance) {
        bytes memory init = bytes.concat(vm.getCode(artifact), arguments);
        require(block.chainid == 31337 && init.length <= 49152);
        assembly ("memory-safe") {
            instance := create(0, add(init, 32), mload(init))
        }
        require(instance.code.length != 0 && instance.code.length <= 24576);
    }

    function _start() private returns (Trial memory x) {
        x = abi.decode(vm.readFileBinary("fixtures/sdk-handover.abi"), (Trial));
        (CompactLink.Start memory start,, bytes memory second,,,) = abi.decode(
            vm.readFileBinary("fixtures/r19/compact/delay-pair-362.abi"),
            (CompactLink.Start, CompactLink.Point, bytes, bytes, bytes, bytes)
        );
        require(keccak256(x.samples[1].advance) == keccak256(abi.encodeCall(IStateBridge.advance, (second))));
        DelayOpenings helper = DelayOpenings(_deploy("DelayOpenings.sol:DelayOpenings", ""));
        bridge = DelayedClock(_deploy("DelayedClock.sol:DelayedClock", abi.encode(start, helper)));
        require(bridge.bootstrap() == x.pin && bridge.latest().blockRoot == start.root);
        require(bridge.authorized(20746) == x.samples[0].state.rosterRoot && bridge.authorized(20747) == 0);
        facts = StateFacts(_deploy("StateFacts.sol:StateFacts", abi.encode(bridge, x.pin)));
        history = NativeHistoryReader(_deploy("NativeHistory.sol:NativeHistoryReader", abi.encode(bridge, x.pin)));
        app = WalletTdhMint(
            _deploy("Examples.sol:WalletTdhMint", abi.encode(bridge, x.pin, facts, x.rule, x.minimum, x.age, x.lag))
        );
    }

    function _reject(address caller, address receiver, bytes memory callData, bytes4 reason) private {
        vm.prank(caller);
        (bool ok, bytes memory reply) = receiver.call(callData);
        require(!ok && bytes4(reply) == reason);
    }

    function _observe(Sample memory s, uint64 expectedWeight) private {
        HandoverVm.Log[] memory logs = vm.getRecordedLogs();
        uint256 published;
        uint256 endorsed;
        for (uint256 i; i < logs.length; ++i) {
            HandoverVm.Log memory entry = logs[i];
            if (entry.emitter != address(bridge)) continue;
            if (entry.topics[0] == keccak256("Endorsed(uint64,bytes32,uint64,uint64,uint32)")) {
                (uint64 weight,,) = abi.decode(entry.data, (uint64, uint64, uint32));
                require(weight == expectedWeight);
                ++endorsed;
            }
            if (entry.topics[0] == keccak256("Advanced(bytes32,uint64,bytes32,uint64)")) {
                require(entry.topics[1] == s.state.blockRoot && uint256(entry.topics[2]) == s.state.height);
                require(keccak256(entry.data) == keccak256(abi.encode(s.state.stateRoot, s.state.nativeTimeMs)));
                ++published;
            }
        }
        require(published == 1 && endorsed == 1);
    }

    function _advance(Sample memory s, address sender, uint64 weight) private {
        require(bytes4(s.advance) == IStateBridge.advance.selector && bytes4(s.query) == StateFacts.walletTdh.selector);
        require(
            bytes4(s.ancestry) == NativeHistoryReader.verify.selector && bytes4(s.mint) == WalletTdhMint.mint.selector
        );
        vm.warp(s.includedAt);
        vm.recordLogs();
        vm.prank(sender);
        (bool ok, bytes memory reply) = address(bridge).call(s.advance);
        require(ok && keccak256(reply) == keccak256(abi.encode(s.state)));
        _observe(s, weight);
        require(keccak256(abi.encode(bridge.latest())) == keccak256(reply));
        (ok, reply) = address(history).staticcall(s.ancestry);
        require(ok && abi.decode(reply, (bool)));
        (ok, reply) = address(facts).staticcall(s.query);
        require(ok && keccak256(reply) == keccak256(s.answer));
    }

    function _handover(Trial memory x) private {
        Sample memory old = x.samples[0];
        Sample memory next = x.samples[1];
        require(old.state.rosterRoot != next.state.rosterRoot);
        // The new list cannot install itself or override the old day's commitment.
        _reject(BACKUP, address(bridge), next.advance, DelayedClock.BadRoster.selector);
        _advance(old, FIRST, 5);
        _reject(x.wallet, address(app), old.mint, WalletTdhMint.BelowMinimum.selector);
        require(bridge.installed(20746) == old.state.rosterRoot);
        require(bridge.authorized(20747) == next.state.rosterRoot && bridge.installed(20747) == 0);
        _reject(BACKUP, address(bridge), x.wrongRoster, NativeRoster.WrongRoster.selector);
        _reject(BACKUP, address(bridge), x.samples[2].advance, NativeRoster.WrongRoster.selector);
        require(bridge.installed(20747) == 0 && bridge.latest().height == 2477);

        _advance(next, BACKUP, 76504);
        require(bridge.installed(20747) == next.state.rosterRoot && bridge.installed(20746) == old.state.rosterRoot);
        _reject(FIRST, address(bridge), next.advance, DelayedClock.BadLink.selector);
        _reject(x.wallet, address(facts), old.query, StateFacts.WrongSnapshot.selector);
        _reject(x.wallet, address(app), next.mint, WalletTdhMint.WrongDay.selector);
    }

    function testSdkHandoverAndEligibility() external {
        Trial memory x = _start();
        _handover(x);
        Sample memory next = x.samples[1];
        Sample memory changed = x.samples[2];
        vm.warp(changed.includedAt);
        _reject(x.wallet, address(app), next.mint, FactConsumer.StaleCheckpoint.selector);
        _advance(changed, BACKUP, 97861);
        require(bridge.installed(20747) == changed.state.rosterRoot && bridge.latest().height == 2741);
        _reject(FIRST, address(bridge), changed.advance, DelayedClock.BadLink.selector);
        _reject(x.wallet, address(facts), next.query, StateFacts.WrongSnapshot.selector);
        _reject(x.wallet, address(facts), x.wrongState, StateProof.WrongBlock.selector);
        _reject(x.wallet, address(app), next.mint, FactConsumer.WrongCheckpoint.selector);
        _reject(BACKUP, address(app), changed.mint, StateFacts.NoWalletOpening.selector);
        require(!app.minted(x.wallet) && !app.minted(BACKUP));
        vm.prank(x.wallet);
        (bool ok, bytes memory reply) = address(app).call(changed.mint);
        require(ok && app.token().ownerOf(abi.decode(reply, (uint256))) == x.wallet);
        _reject(x.wallet, address(app), changed.mint, WalletTdhMint.AlreadyMinted.selector);
    }
}
