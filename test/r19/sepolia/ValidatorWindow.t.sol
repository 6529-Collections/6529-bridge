// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {CheckpointBls} from "../CheckpointBls.sol";
import {StandingVm} from "./CertifiedStanding.t.sol";
import {DailyProof} from "./DailyWallet.sol";
import {TrialXmss} from "./SynchronizedStanding.sol";
import {ValidatorWindow as Window} from "./ValidatorWindow.sol";
import {WindowReader} from "./WindowReader.sol";

abstract contract WindowTestBase {
    StandingVm constant vm = StandingVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    Window feed;
    WindowReader reader;

    function install(bytes32 pin, Window.Start memory start) internal {
        vm.startPrank(0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266);
        feed = new Window(pin, start, vm.readFileBinary("fixtures/r19/lean-xmss/init.bin"));
        reader = new WindowReader(feed);
        vm.stopPrank();
        require(address(feed) == 0x5FbDB2315678afecb367f032d93F642f64180aa3);
        require(feed.anchor() == pin && feed.latest() == start.root && feed.epoch() == start.epoch);
    }

    function ensureNext(Window.Frame memory frame, uint256 i) internal {
        uint64 last = feed.height();
        uint64 beforeEpoch = feed.epoch();
        feed.submit(frame);
        require(feed.next() == i + 1 && feed.height() > last && feed.epoch() == beforeEpoch + 8);
        vm.expectRevert(Window.BadSequence.selector);
        feed.submit(frame);
    }
}

contract ValidatorWindowTest is WindowTestBase {
    // Registered before epoch 94. Covers the epoch 86 checkpoint and
    // public signer commitments. No future heights or results.
    bytes32 constant PIN = 0x31d48f790060949016887a7e254845a2d00d3a5c9872b158d56ea973f39b6b0c;

    struct Read {
        address wallet;
        bytes[3] proofs;
        DailyProof.Opening opening;
    }

    function inputs() private view returns (Window.Start memory start, Window.Frame[8] memory frames) {
        return abi.decode(vm.readFileBinary("fixtures/r19/block-tdh.abi"), (Window.Start, Window.Frame[8]));
    }

    function readings() private view returns (Read[8] memory) {
        return abi.decode(vm.readFileBinary("fixtures/r19/block-tdh-readings.abi"), (Read[8]));
    }

    function setUp() public {
        (Window.Start memory start,) = inputs();
        install(PIN, start);
    }

    function testEightLinkedSamplesAndNativeWalletProofs() public {
        (, Window.Frame[8] memory frames) = inputs();
        Read[8] memory r = readings();
        vm.expectRevert(WindowReader.NoSample.selector);
        reader.walletAtLatest(r[0].wallet, r[0].proofs, r[0].opening);
        uint32 prior;
        uint64 first;
        uint64 latest;
        uint256 changes;
        for (uint256 i; i < 8; ++i) {
            ensureNext(frames[i], i);
            (uint32 day, uint64 wallet, uint64 identity, uint32 basis, uint64 weight) =
                reader.walletAtLatest(r[i].wallet, r[i].proofs, r[i].opening);
            require(r[i].wallet == r[0].wallet && day >= prior && wallet == identity && wallet > 0);
            require(basis <= day && weight > 0);
            if (i == 0) first = wallet;
            if (i > 0 && wallet != latest) ++changes;
            if (i > 0) {
                vm.expectRevert(StateProof.WrongBlock.selector);
                reader.walletAtLatest(r[i - 1].wallet, r[i - 1].proofs, r[i - 1].opening);
            }
            prior = day;
            latest = wallet;
        }
        require(first == 27272 && changes == 2 && latest == 28746);
        require(feed.epoch() == 150 && feed.rule() == 5);
    }

    function testPreviousEpochAndKeyAreBoundToThePin() public {
        (Window.Start memory start, Window.Frame[8] memory frames) = inputs();
        bytes memory init = vm.readFileBinary("fixtures/r19/lean-xmss/init.bin");
        start.height++;
        vm.expectRevert(Window.BadStart.selector);
        new Window(PIN, start, init);
        vm.expectRevert(Window.BadSequence.selector);
        feed.submit(frames[1]);
        frames[0].pubkey[2] ^= bytes1(0x01);
        vm.expectRevert(Window.BadProposer.selector);
        feed.submit(frames[0]);
        require(feed.next() == 0);
    }

    function testRejectsAnotherCheckpointAndAnotherSignature() public {
        (, Window.Frame[8] memory frames) = inputs();
        bytes memory old = frames[0].finality[1];
        frames[0].finality[1] = frames[1].finality[1];
        vm.expectRevert(StateProof.WrongBlock.selector);
        feed.submit(frames[0]);
        frames[0].finality[1] = old;
        frames[0].shares = frames[1].shares;
        vm.expectRevert(Window.BadVote.selector);
        feed.submit(frames[0]);
        require(feed.next() == 0);
    }

    function testRejectsInvalidProposalAndWrongChain() public {
        (, Window.Frame[8] memory frames) = inputs();
        vm.chainId(11155111);
        vm.expectRevert(TrialXmss.WrongVerifier.selector);
        feed.submit(frames[0]);
        vm.chainId(31337);
        frames[0].signaturePoint[0] ^= bytes1(0x01);
        vm.expectRevert(CheckpointBls.InvalidPoint.selector);
        feed.submit(frames[0]);
        require(feed.next() == 0);
    }
}

contract ValidatorNativeSignerTest is WindowTestBase {
    // Separate enrollment at epoch 160. These signatures were created with
    // leanVM and checked by both the Python reference and the EVM.
    bytes32 constant PIN = 0x5b893d58f73593c272a825d03057271ca5447efb8c3fe6d06ba88dd38bb42fbe;

    function testNativeSignerAndNewDayCrossing() public {
        (Window.Start memory start, Window.Frame[8] memory frames) =
            abi.decode(vm.readFileBinary("fixtures/r19/block-tdh-native.abi"), (Window.Start, Window.Frame[8]));
        ValidatorWindowTest.Read[8] memory r =
            abi.decode(vm.readFileBinary("fixtures/r19/block-tdh-native-readings.abi"), (ValidatorWindowTest.Read[8]));
        install(PIN, start);
        for (uint256 i; i < 8; ++i) {
            ensureNext(frames[i], i);
            (uint32 day, uint64 wallet, uint64 identity,,) =
                reader.walletAtLatest(r[i].wallet, r[i].proofs, r[i].opening);
            require(wallet == identity && r[i].wallet == r[0].wallet);
            if (i < 2) require(day == 20750 && wallet == 28746);
            else if (i < 7) require(day == 20751 && wallet == 29581);
            else require(day == 20752 && wallet == 30411);
        }
        require(feed.epoch() == 224 && feed.rule() == 7);
    }
}
