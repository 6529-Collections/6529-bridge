// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";
import {CompactLink} from "./CompactLink.sol";
import {LinkProofs} from "./LinkProofs.sol";
import {ClockLink, ClockOpenings} from "./ClockLink.sol";

interface ClockLinkVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 reason) external;
}

/// Calendar conformance only. Signed paths are exercised against the live export.
contract ClockProbe is ClockLink {
    constructor(bytes32 expected, Start memory start, Point memory a, ClockOpenings helper)
        ClockLink(expected, start, a, helper)
    {}

    function requireFields(StateFields memory state, uint64 slot) external view {
        _fields(state, slot);
    }
}

contract ClockLinkTest {
    bytes32 private constant PIN = 0xd18034e9a174b62fd6a526229c0e95e2a6c238ff93b4107795ecb2cbc3ddada3;
    ClockLinkVm private constant vm = ClockLinkVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function _setup() private view returns (CompactLink.Start memory start, CompactLink.Point memory initial) {
        bytes memory data = vm.readFileBinary("fixtures/r19/native/clock.abi");
        require(sha256(data) == 0x98ed14b03b372d8a3e9e5f01da491873d7b76551f86bee8441a49d435fc5db15);
        start = abi.decode(data, (CompactLink.Start));
        initial.state = start.state;
    }

    function _pin(CompactLink.Start memory start, CompactLink.Point memory a, address helper)
        private
        view
        returns (bytes32)
    {
        return keccak256(
            abi.encode(
                keccak256("6529.RealizedLink.v1"),
                keccak256(abi.encode(start)),
                keccak256(abi.encode(a)),
                helper.codehash
            )
        );
    }

    function testExactOriginScheduleAndOpeningCode() external {
        (CompactLink.Start memory start, CompactLink.Point memory a) = _setup();
        ClockOpenings p = new ClockOpenings();
        require(PIN == _pin(start, a, address(p)));
        ClockLink feed = new ClockLink(PIN, start, a, p);
        require(
            feed.latest().height == 0 && feed.latest().blockRoot == start.root
                && feed.latest().nativeTimeMs == 20746 * 86400000
        );
        require(feed.authorized(20746) == start.state.rosterRoot && feed.authorized(20747) == 0);
        LinkProofs older = new LinkProofs();
        bytes32 changed = _pin(start, a, address(older));
        vm.expectRevert(CompactLink.BadBootstrap.selector);
        new ClockLink(changed, start, a, ClockOpenings(address(older)));
        start.schedule[17] ^= bytes32(uint256(1));
        changed = _pin(start, a, address(p));
        vm.expectRevert(CompactLink.BadBootstrap.selector);
        new ClockLink(changed, start, a, p);
    }

    function testOneClockBeforeAfterFixAndLastScheduledSlot() external {
        (CompactLink.Start memory start, CompactLink.Point memory a) = _setup();
        ClockProbe test = new ClockProbe(PIN, start, a, new ClockOpenings());
        StateFields memory state = start.state;
        for (uint32 i; i < 18; ++i) {
            state.ruleVersion = i + 1;
            state.ruleScheduleRoot = start.schedule[i];
            for (uint32 j; j < 4; ++j) {
                uint64 slot = 2880 * i + (j == 0 ? 0 : j == 1 ? 2639 : j == 2 ? 2640 : 2879);
                state.height = slot;
                state.epoch = slot / 8;
                state.nativeTime = 20746 * 86400000 + slot * 30000;
                state.nextRosterRoot = j < 2 ? bytes32(0) : bytes32(uint256(9));
                state.nextRosterHeight = j < 2 ? 0 : 2880 * (i + 1);
                test.requireFields(state, slot);
                state.nextRosterHeight++;
                vm.expectRevert(CompactLink.BadBlock.selector);
                test.requireFields(state, slot);
            }
        }
        vm.expectRevert(CompactLink.BadBlock.selector);
        test.requireFields(state, 51840);
    }
}
