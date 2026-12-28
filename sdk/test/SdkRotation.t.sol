// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {BlsWindow} from "../../test/r19/shs/BlsWindow.sol";
import {RotationFixture as Fixture} from "../../test/r19/shs/RotationFixture.sol";
import {RotationLink} from "../../test/r19/shs/RotationLink.sol";
import {RotationOpenings} from "../../test/r19/shs/RotationOpenings.sol";
import {RotationRoster} from "../../test/r19/shs/RotationRoster.sol";
import {ShsFixture} from "../../test/r19/shs/ShsRelay.t.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {StateFacts} from "../../test/r19/state/StateFacts.sol";
import {SdkShs} from "./SdkShs.sol";

/// Materialize all three SDK updates against a single local registered rotation.
contract SdkRotation is SdkShs {
    RotationLink private bridge;
    StateFacts private facts;
    RotationRoster private lists;

    struct Read {
        bytes query;
        bytes32 answer;
    }

    function _start(bytes32[5] memory pins) private {
        require(block.chainid == 31337);
        BlsWindow window = Fixture.window();
        require(window.configPin() == pins[0] && window.plan() == pins[1] && window.grantPin() == 0);
        lists = new RotationRoster();
        RotationOpenings openings = new RotationOpenings();
        require(address(lists).codehash == pins[2] && address(openings).codehash == pins[3]);
        (Wire.Prior[4] memory prior,) = Fixture.prior();
        bridge = new RotationLink(window, Fixture.verifier(), lists, openings, pins[4], prior[0]);
        require(bridge.bootstrap() == pins[4] && bridge.latest().blockRoot == Fixture.AUTH);
        require(bridge.latest().height == 264 && bridge.latest().verifierVersion == 5);
        facts = new StateFacts(bridge, pins[4]);
    }

    function _checkRegistration(Read memory read) private view {
        require(bytes4(read.query) == StateFacts.values.selector);
        (bool ok, bytes memory result) = address(facts).staticcall(read.query);
        require(ok && keccak256(result) == read.answer);
    }

    function _reject(bytes memory query) private view {
        (bool ok,) = address(facts).staticcall(query);
        require(!ok);
    }

    function _matches(Sample memory step, bytes memory proof) private view {
        bytes32 root = bridge.latest().blockRoot;
        bytes memory expected = abi.encodeCall(facts.value, (root, ShsFixture.nicKey(), proof));
        require(keccak256(step.query) == keccak256(expected));
        _claim(facts, step);
    }

    function _roster(uint32 day, uint256 count, uint64 total) private view {
        bytes32 root = bridge.duties().roster(day);
        require(bridge.latest().rosterRoot == root);
        require(lists.ids(root).length == count && lists.weights(root).w == total);
    }

    function testSdkRotation() external {
        (bytes32[5] memory pins, Sample[3] memory steps, Read[2] memory reads) =
            abi.decode(vm.readFileBinary("fixtures/sdk-rotation.abi"), (bytes32[5], Sample[3], Read[2]));
        _start(pins);
        bytes[] memory paths = Fixture.links();
        (, bytes memory older, bytes memory newer) = Fixture.suffix();
        for (uint256 i; i < 3; ++i) {
            require(keccak256(steps[i].update) == keccak256(abi.encodeCall(bridge.advance, (paths[i]))));
            if (i > 0) require(steps[i].operator != steps[i - 1].operator);
        }
        _checkRegistration(reads[0]);
        bridge.install(Fixture.day(20747));
        _reject(steps[0].query);
        vm.prank(steps[2].operator);
        (bool early,) = address(bridge).call{gas: 120000}(steps[0].update);
        require(!early && bridge.latest().height == 264);

        _advance(bridge, steps[0]);
        require(bridge.latest().height == 552 && bridge.duties().roster(20748) == 0);
        _roster(20747, 6, 106500);
        _matches(steps[0], older);
        _refuseReplay(bridge, steps[0]);

        _checkRegistration(reads[1]);
        _reject(steps[1].query);
        _advance(bridge, steps[1]);
        require(bridge.latest().height == 584 && bridge.transition() != 0);
        _roster(20748, 5, 90000);
        _matches(steps[1], newer);
        _reject(steps[0].query);
        _reject(abi.encodeCall(facts.value, (bridge.latest().blockRoot, ShsFixture.nicKey(), older)));
        _refuseReplay(bridge, steps[1]);

        _advance(bridge, steps[2]);
        require(bridge.latest().height == 592 && bridge.latest().epoch == 74);
        _roster(20748, 5, 90000);
        _reject(steps[0].query);
        _reject(steps[1].query);
        _refuseReplay(bridge, steps[2]);
    }
}
