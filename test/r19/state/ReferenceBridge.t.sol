// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IStateBridge, FinalizedState} from "./IStateBridge.sol";
import {ReferenceBridge} from "./ReferenceBridge.sol";
import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {NativeRelay} from "../native/NativeRelay.sol";
import {NativeStanding} from "../native/NativeStanding.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeRoster} from "../native/NativeRoster.sol";

interface ReferenceVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 selector) external;
    function prank(address sender) external;
}

contract ReferenceBridgeTest {
    ReferenceVm constant VM = ReferenceVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 constant PIN = 0xe2d18d5e2b2183edc0231607414afcd6650ec87966c053ddc1eff25157ec4d8e;

    struct Claim {
        address wallet;
        bytes[3] paths;
        NativeStanding.Opening opening;
    }

    function suffix(NativeEvidence.Frame[] memory frames, uint256 from, uint256 end)
        private
        pure
        returns (NativeEvidence.Frame[] memory part)
    {
        part = new NativeEvidence.Frame[](end - from);
        for (uint256 i = 0; i < part.length; ++i) {
            part[i] = frames[from + i];
        }
    }

    function fieldsHash(bytes memory proof) private pure returns (bytes32 digest) {
        require(proof.length >= 38);
        assembly ("memory-safe") { digest := mload(add(proof, 38)) }
    }

    function testPublishTwoStatesWithOneInterveningDayAndRecoverAStalledAttempt() external {
        (
            NativeRelay.Start memory anchor,
            NativeRoster.Entry[] memory roster,
            NativeRoster.Entry[] memory nextRoster,
            NativeEvidence.Frame[] memory frames,
            Claim[] memory facts
        ) = abi.decode(
            VM.readFileBinary("fixtures/r19/native-votes.abi"),
            (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[], Claim[])
        );
        NativeRelay source = new NativeRelay(PIN, anchor);
        VM.expectRevert(ReferenceBridge.WrongSource.selector);
        new ReferenceBridge(source, bytes32(uint256(PIN) + 1));
        IStateBridge bridge = new ReferenceBridge(source, PIN);
        VM.expectRevert(ReferenceBridge.Uninitialized.selector);
        bridge.latest();
        source.openRoster(20746, roster);
        for (uint256 i = 0; i < 36; i += 12) {
            source.relay(suffix(frames, i, i + 12));
        }

        bytes memory initial =
            abi.encode(bytes32(0), suffix(frames, 36, 40), frames[23].state, fieldsHash(facts[0].paths[0]));
        VM.prank(address(1_100));
        FinalizedState memory a = bridge.advance(initial);
        require(a.height == 24 && a.epoch == 3 && a.stateRoot == StateV2.hash(frames[23].state));
        require(a.rosterRoot == anchor.state.rosterRoot && a.network == source.network());
        VM.expectRevert(ReferenceBridge.WrongParent.selector);
        bridge.advance(initial);

        // The reference source still has to process the intervening
        // history. The application contract publishes none of it.
        for (uint256 i = 40; i < 316; i += 12) {
            if (i == 280) source.openRoster(20747, nextRoster);
            source.relay(suffix(frames, i, i + 12));
        }
        require(source.height() == 316 && bridge.latest().blockRoot == a.blockRoot);
        NativeEvidence.Frame[] memory tail = suffix(frames, 316, 327);
        bytes32 fields = fieldsHash(facts[3].paths[0]);
        bytes memory proof = abi.encode(a.blockRoot, tail, frames[310].state, fields);

        VM.expectRevert(ReferenceBridge.WrongFinalizedState.selector);
        bridge.advance(abi.encode(a.blockRoot, tail, frames[310].state, bytes32(uint256(fields) ^ 1)));
        require(source.height() == 316 && bridge.latest().height == 24);
        VM.prank(address(1_101));
        FinalizedState memory e = bridge.advance(proof);
        require(e.height == 311 && e.epoch == 39 && e.rule == 2 && e.slot == 312);
        require(e.stateRoot == StateV2.hash(frames[310].state) && e.rosterRoot != a.rosterRoot);
        require(e.scheduleRoot != a.scheduleRoot && e.continuation != a.continuation);
        require(e.nativeTimeMs == source.T0() + 312 * 300000 && e.blockRoot == bridge.latest().blockRoot);
        VM.expectRevert(ReferenceBridge.WrongParent.selector);
        bridge.advance(proof);
        VM.expectRevert(ReferenceBridge.NotNewer.selector);
        bridge.advance(abi.encode(e.blockRoot, suffix(frames, 327, 327), frames[310].state, fields));
    }
}
