// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {RecoveryReplay, CertifiedStanding, StandingBase} from "./CertifiedStanding.sol";
import {StandingVm, CertifiedStandingTest} from "./CertifiedStanding.t.sol";
import {SynchronizedStanding, SynchronizedQuorum, TrialXmss} from "./SynchronizedStanding.sol";

contract SynchronizedStandingTest {
    StandingVm constant vm = StandingVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    uint64 constant START = 1798022736;
    bytes32 constant SEATS = 0x54e877eaa0b7bf4a2953862d6d112007700071daf6cae5267ca300c8c0317d1f;
    bytes32 constant REGISTRY = 0x1b7062b3d0a3fcbaaba9d115c906f91320e67c4b9b36456db3126f2728d812c9;

    struct Shares {
        uint8 mask;
        bytes signatures;
    }

    RecoveryReplay feed;
    SynchronizedStanding reader;

    function creation() private view returns (bytes memory) {
        return vm.readFileBinary("fixtures/r19/lean-xmss/init.bin");
    }

    function inputs()
        private
        view
        returns (CertifiedStandingTest.Run memory r, bytes[6] memory keys, Shares[3] memory s)
    {
        (r.roots, r.steps) = abi.decode(
            vm.readFileBinary("fixtures/r19/certified-standing.abi"), (bytes32[47], CertifiedStandingTest.Step[])
        );
        bytes32[6] memory ids;
        (ids, keys, s) =
            abi.decode(vm.readFileBinary("fixtures/r19/synchronized.abi"), (bytes32[6], bytes[6], Shares[3]));
        uint64[6] memory weight;
        for (uint256 i; i < 6; ++i) {
            weight[i] = 90000;
        }
        require(keccak256(abi.encode(ids, weight)) == SEATS && keccak256(abi.encode(SEATS, keys)) == REGISTRY);
    }

    function setUp() public {
        (CertifiedStandingTest.Run memory r, bytes[6] memory keys,) = inputs();
        bytes memory init = creation();
        vm.warp(START);
        vm.startPrank(0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266);
        feed = new RecoveryReplay(r.roots);
        reader = new SynchronizedStanding(feed, init, keys, REGISTRY);
        vm.stopPrank();
        require(address(feed) == 0x5FbDB2315678afecb367f032d93F642f64180aa3, "feed");
        require(address(reader) == 0xe7f1725E7734CE288F8367e1Bb143E90bb3F0512, "app");
    }

    function translate(bytes calldata original, Shares memory s) external pure returns (bytes memory) {
        require(bytes4(original[:4]) == CertifiedStanding.certify.selector);
        (bytes32 root, bytes32[18] memory state, CertifiedStanding.Shares memory slh) =
            abi.decode(original[4:], (bytes32, bytes32[18], CertifiedStanding.Shares));
        require(slh.mask == s.mask);
        return abi.encodeCall(SynchronizedStanding.certify, (root, state, s.mask, s.signatures));
    }

    function run(CertifiedStandingTest.Run memory r, Shares[3] memory s, uint256 end) private {
        uint256 j;
        for (uint256 i; i < end; ++i) {
            CertifiedStandingTest.Step memory step = r.steps[i];
            vm.warp(START + step.elapsed);
            vm.roll(100 + i);
            require(step.target == address(feed) || step.target == address(reader));
            if (i == 4 || i == 12 || i == 16) step.data = this.translate(step.data, s[j++]);
            (bool ok, bytes memory reason) = step.target.call(step.data);
            if (!ok) {
                assembly ("memory-safe") {
                    revert(add(reason, 32), mload(reason))
                }
            }
            if (i == 5 || i == 13 || i == 17) {
                StandingBase.Ratings memory rating = reader.atTip(1800);
                uint64 height = i == 5 ? 12 : i == 13 ? 36 : 46;
                require(rating.checkpoint.root == r.roots[height - 8] && rating.checkpoint.height == height);
                require(rating.nic == (i == 5 ? int128(31) : i == 13 ? int128(27) : int128(36)) && rating.rep == 17);
                require(rating.observedBlock == rating.checkpoint.certifiedBlock + 1);
                require(reader.historical(rating.checkpoint.root).dayBoundary == 0);
            }
        }
    }

    function testSameStandingAndExpiryAcrossDayChange() public {
        (CertifiedStandingTest.Run memory r,, Shares[3] memory s) = inputs();
        run(r, s, 18);
        require(reader.atTip(180).nic == 36);
        vm.warp(START + 1308);
        vm.expectRevert(StandingBase.Expired.selector);
        reader.atTip(180);
        require(reader.atTip(1800).nic == 36);
        vm.warp(START + 2105);
        vm.expectRevert(StandingBase.Expired.selector);
        reader.atTip(1800);
        require(reader.historical(r.roots[4]).ratings.nic == 31);
    }

    function expect(bytes memory payload, bytes4 reason) private {
        (bool ok, bytes memory errorData) = address(reader).call(payload);
        require(!ok && bytes4(errorData) == reason);
    }

    function testRequiresAssignedLeafAndQuorumBeforeTheFirstRead() public {
        (CertifiedStandingTest.Run memory r,, Shares[3] memory s) = inputs();
        run(r, s, 4);
        bytes memory first = this.translate(r.steps[4].data, s[0]);
        s[0].signatures[3] = 0x01;
        expect(this.translate(r.steps[4].data, s[0]), SynchronizedQuorum.WrongDuty.selector);
        s[0].signatures[3] = 0x00;
        s[0].signatures[100] ^= 0x01;
        expect(this.translate(r.steps[4].data, s[0]), SynchronizedQuorum.InvalidShare.selector);
        vm.expectRevert(StandingBase.Unavailable.selector);
        reader.atTip(1800);
        SynchronizedQuorum v = reader.verifier();
        vm.expectRevert(SynchronizedQuorum.WrongQuorum.selector);
        v.quorum(218, 0, 15, s[0].signatures);
        vm.expectRevert(SynchronizedQuorum.WrongDuty.selector);
        v.quorum(250, 0, 31, s[0].signatures);
        (bool ok,) = address(reader).call(first);
        require(ok);
        expect(first, StandingBase.AlreadyRecorded.selector);
        vm.expectRevert(StandingBase.Unavailable.selector);
        reader.atTip(1800);
    }

    function testFixedVerifierAndDistinctSeatKeys() public {
        (, bytes[6] memory keys,) = inputs();
        bytes memory init = creation();
        bytes memory other = hex"00";
        vm.expectRevert(TrialXmss.WrongVerifier.selector);
        new SynchronizedQuorum(other, SEATS, keys, REGISTRY, 218);
        keys[1] = keys[0];
        vm.expectRevert(SynchronizedQuorum.WrongRegistry.selector);
        new SynchronizedQuorum(init, SEATS, keys, REGISTRY, 218);
        bytes32 duplicatePin = keccak256(abi.encode(SEATS, keys));
        vm.expectRevert(SynchronizedQuorum.WrongRegistry.selector);
        new SynchronizedQuorum(init, SEATS, keys, duplicatePin, 218);
    }
}
