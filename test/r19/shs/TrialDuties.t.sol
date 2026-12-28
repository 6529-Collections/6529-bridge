// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {BlsWindow} from "./BlsWindow.sol";
import {PrefixFixture, PrefixVm} from "./BlsWindow.t.sol";
import {NativeDuty} from "./NativeDuty.sol";
import {TrialDuties} from "./TrialDuties.sol";

library TrialFixture {
    PrefixVm constant VM = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 internal constant GRANT = 0x1d3135ac3109b27d2a9becf2748c6c3fc386078da89912a62090dc9e98f2312b;
    bytes32 internal constant MANIFEST = 0x6a4c2b8ab847b747fa6c665e96674d6e50bd755d90589bb91d34b02889849cbc;

    function load(BlsWindow window)
        internal
        view
        returns (NativeDuty.Day memory day, bytes32[] memory heads, bytes memory code)
    {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/trial-01.abi");
        require(sha256(data) == 0xb79dc735292f9de642279df17b40f6c09da9f0c40028232ad908d918f91d8ab8);
        NativeDuty.Config memory c;
        (c, day, heads) = abi.decode(data, (NativeDuty.Config, NativeDuty.Day, bytes32[]));
        require(NativeDuty.configPin(c) == window.configPin() && NativeDuty.grantPin(window.configPin(), day) == GRANT);
        code = VM.readFileBinary("fixtures/r19/lean-xmss/init.bin");
    }

    function start() internal returns (TrialDuties result) {
        BlsWindow window = PrefixFixture.startWindow(GRANT);
        (NativeDuty.Day memory day, bytes32[] memory heads, bytes memory code) = load(window);
        result = new TrialDuties(window, MANIFEST, day, heads, code, "");
    }
}

contract TrialDutiesTest {
    PrefixVm constant vm = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function testRegisteredWindowCannotAcceptThePinnedTrial() public {
        BlsWindow w = PrefixFixture.startWindow(0);
        (NativeDuty.Day memory day, bytes32[] memory heads, bytes memory code) = TrialFixture.load(w);
        require(w.grantPin() == 0);
        bytes32 domain = keccak256("6529.RegisteredShsWindow.v1");
        require(w.plan() == keccak256(abi.encode(domain, PrefixFixture.PIN, w.configPin())));
        vm.expectRevert(TrialDuties.BadSetup.selector);
        new TrialDuties(w, TrialFixture.MANIFEST, day, heads, code, "");
        vm.expectRevert(TrialDuties.BadSetup.selector);
        new TrialDuties(w, bytes32(0), day, heads, code, "");
        vm.expectRevert(TrialDuties.BadSetup.selector);
        new TrialDuties(w, TrialFixture.MANIFEST, day, heads, code, hex"01");
    }

    function testPinnedGrantAndRandomnessCommitments() public {
        TrialDuties d = TrialFixture.start();
        BlsWindow w = d.prefix();
        require(d.manifest() == TrialFixture.MANIFEST && d.network() == w.network());
        require(d.roster() == w.authorized(20747));
        (NativeDuty.Day memory day, bytes32[] memory heads, bytes memory code) = TrialFixture.load(w);
        vm.expectRevert(TrialDuties.BadSetup.selector);
        new TrialDuties(w, TrialFixture.MANIFEST, day, heads, code, hex"01");
        bytes32 old = heads[0];
        heads[0] = heads[1];
        vm.expectRevert(TrialDuties.BadSetup.selector);
        new TrialDuties(w, TrialFixture.MANIFEST, day, heads, code, "");
        heads[0] = old;
        vm.expectRevert(TrialDuties.BadSetup.selector);
        new TrialDuties(w, bytes32(uint256(1)), day, heads, code, "");
        day.grants[0].keys[0] = day.grants[1].keys[0];
        vm.expectRevert(NativeDuty.WrongGrant.selector);
        new TrialDuties(w, TrialFixture.MANIFEST, day, heads, code, "");
        vm.expectRevert(TrialDuties.BadReveal.selector);
        d.revealed(288, 0, old, old, "");
        vm.expectRevert(TrialDuties.BadReveal.selector);
        d.revealed(352, 0, old, old, "");
        vm.expectRevert(TrialDuties.InvalidDuty.selector);
        d.checkVote(287, 288, 0, old, old, 34, old, old, "");
    }
}
