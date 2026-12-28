// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "../compact/CompactLink.sol";
import {LinkProofs} from "../compact/LinkProofs.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {WalletTdhReader as Tdh} from "../../../src/r19/WalletTdhReader.sol";
import {NativeStatus, SepoliaNativeReplay} from "./NativeStatus.sol";

interface StatusVm {
    function chainId(uint256 id) external;
    function expectRevert(bytes4 reason) external;
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function prank(address sender) external;
}

contract NativeStatusTest {
    StatusVm private constant vm = StatusVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant PIN = 0xae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1;

    struct Leaf {
        Tdh.Standing standing;
        uint32 index;
        bytes32[] siblings;
    }

    function fixture() private view returns (CompactLink.Start memory, CompactLink.Point memory, bytes memory) {
        bytes memory data = vm.readFileBinary("fixtures/r19/state/prooflive-link.abi");
        require(sha256(data) == 0xaca550111eddf6d5ca833570c5dfb43aed29b32535875a60a70286ef19782e0c);
        return abi.decode(data, (CompactLink.Start, CompactLink.Point, bytes));
    }

    function proof() private view returns (NativeStatus.Evidence memory) {
        bytes memory data = vm.readFileBinary("fixtures/r19/state/prooflive.abi");
        require(sha256(data) == 0x8461a1aff6c3f8af336d9c78a79a17c6430ada118644b0f766940ee20d9185bb);
        (,,,, bytes[] memory p, Leaf memory leaf) = abi.decode(data, (bytes, address, bytes32, bytes32, bytes[], Leaf));
        return NativeStatus.Evidence(
            [p[3], p[4]], p[6], p[7], p[8], Tdh.Proofs(p[0], p[1], leaf.standing, leaf.index, leaf.siblings)
        );
    }

    function createPilot() private returns (NativeStatus app, SepoliaNativeReplay feed, bytes memory update) {
        (CompactLink.Start memory start, CompactLink.Point memory a, bytes memory data) = fixture();
        vm.chainId(11155111);
        feed = new SepoliaNativeReplay(start, a, new LinkProofs());
        require(feed.bootstrap() == PIN && feed.latest().height == 1743);
        app = new NativeStatus(feed);
        update = data;
    }

    function testFiniteAndLocalChainsAreSeparate() external {
        (CompactLink.Start memory start, CompactLink.Point memory a, bytes memory data) = fixture();
        LinkProofs helper = new LinkProofs();
        vm.expectRevert(CompactLink.BadBootstrap.selector);
        new SepoliaNativeReplay(start, a, helper);
        CompactLink local = new CompactLink(PIN, start, a, helper);
        vm.chainId(11155111);
        vm.expectRevert(CompactLink.BadBootstrap.selector);
        new CompactLink(PIN, start, a, helper);
        vm.expectRevert(CompactLink.BadSequence.selector);
        local.advance(data);
        SepoliaNativeReplay feed = new SepoliaNativeReplay(start, a, helper);
        vm.chainId(1);
        vm.expectRevert(CompactLink.BadSequence.selector);
        feed.advance(data);
        vm.expectRevert(CompactLink.BadBootstrap.selector);
        new SepoliaNativeReplay(start, a, helper);
        require(feed.latest().height == 1743);
    }

    function testSeparateRelayAndHistoricalPublication() external {
        (NativeStatus app, SepoliaNativeReplay feed, bytes memory data) = createPilot();
        NativeStatus.Evidence memory p = proof();
        vm.expectRevert(NativeStatus.WrongPilot.selector);
        app.read(p);
        vm.prank(address(0xa1));
        feed.advance(data);
        require(feed.latest().height == 1855);
        vm.prank(address(0xb2));
        bytes32 digest = app.record("", p);
        require(app.digest() == digest && digest != 0);
        NativeStatus.Observation memory v = app.read(p);
        require(v.principal == 0xad87ebe496a9a9c5d7b32b38868f0ce869ddc381d8182c4af984b19ea00e8204);
        require(v.cycle == 20752 && v.walletTdh == 24540 && v.identityTdh == 24540);
        require(v.nic == 36 && v.art == 17 && v.rep == 17);
        vm.expectRevert(NativeStatus.AlreadyStored.selector);
        app.record("", p);
        vm.expectRevert(CompactLink.BadSequence.selector);
        feed.advance(data);
    }

    function testWrongCategoryRollsBackThenExactClaimsPublishAtomically() external {
        (NativeStatus app, SepoliaNativeReplay feed, bytes memory data) = createPilot();
        NativeStatus.Evidence memory p = proof();
        p.art = p.rep;
        vm.expectRevert(StateProof.WrongKey.selector);
        app.record(data, p);
        require(feed.latest().height == 1743 && app.digest() == 0);
        bytes32 digest = app.record(data, proof());
        require(app.digest() == digest && digest != 0 && feed.latest().blockRoot == feed.END());
    }
}
