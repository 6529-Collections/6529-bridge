// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {SepoliaIdentityReplay, SepoliaStandingDemo} from "./SepoliaIdentity.sol";
import {CheckedScheduleFixture, CheckedScheduleReplay} from "../CheckedScheduleFixture.sol";
import {CheckpointReplay} from "../CheckpointReplay.sol";
import {IdentityReader} from "../../../src/r19/IdentityReader.sol";
import {WalletTdhReader} from "../../../src/r19/WalletTdhReader.sol";
import {Outbox} from "../../../src/Outbox.sol";

interface ChainVm {
    function chainId(uint256) external;
}

contract SepoliaIdentityTest is CheckedScheduleFixture {
    SepoliaIdentityReplay private receiver;
    SepoliaStandingDemo private demo;
    bytes32[35] private roots;

    function setUp() public {
        // The ordinary checked fixture only loads the JSON inputs.
        loadCheckedHistory();
        for (uint256 i; i < 35; ++i) {
            roots[i] = cpVm.parseJsonBytes32(historyJson, string.concat(".blocks[", cpVm.toString(i), "].root"));
        }
        ChainVm(address(cpVm)).chainId(11155111);
        receiver = new SepoliaIdentityReplay(roots);
        replay = receiver;
        demo = new SepoliaStandingDemo(receiver);
        receiver.openRoster(20787, rosterAt(0));
    }

    function testDestinationAndHistoryAreFixed() public {
        cpVm.expectRevert(CheckpointReplay.WrongProfile.selector);
        new CheckedScheduleReplay();
        roots[1] = roots[0];
        cpVm.expectRevert(CheckpointReplay.WrongProfile.selector);
        new SepoliaIdentityReplay(roots);
        ChainVm(address(cpVm)).chainId(1);
        cpVm.expectRevert(CheckpointReplay.WrongProfile.selector);
        new SepoliaIdentityReplay(roots);
        cpVm.expectRevert(CheckpointReplay.WrongProfile.selector);
        receiver.relay(frameAt(432));
    }

    function batch(uint64 start, uint64 end) private {
        CheckpointReplay.Frame[] memory frames = new CheckpointReplay.Frame[](end - start + 1);
        for (uint64 i = start; i <= end; ++i) {
            frames[i - start] = frameAt(i);
        }
        receiver.relayBatch(frames);
    }

    function publish(uint64 height, bytes4 failure) private {
        uint256 index = height - 8;
        string memory path = string.concat(".blocks[", cpVm.toString(index), "].proofs.");
        IdentityReader.Proofs memory nic = IdentityReader.Proofs(
            cpVm.parseJsonBytes(historyJson, string.concat(path, "binding")),
            cpVm.parseJsonBytes(historyJson, string.concat(path, "principal")),
            cpVm.parseJsonBytes(historyJson, string.concat(path, "nic"))
        );
        bytes memory rep = cpVm.parseJsonBytes(historyJson, string.concat(path, "rep"));
        address[] memory wallets = abi.decode(cpVm.parseJson(historyJson, ".wallets"), (address[]));
        for (uint256 i = 1; i < wallets.length; ++i) {
            for (uint256 j = i; j > 0 && wallets[j] < wallets[j - 1]; --j) {
                (wallets[j], wallets[j - 1]) = (wallets[j - 1], wallets[j]);
            }
        }
        require(wallets[2] == demo.TEST_WALLET());
        bytes32[6] memory leaves;
        for (uint256 i; i < 6; ++i) {
            address w = wallets[i];
            leaves[i] = keccak256(
                abi.encode(keccak256("6529.TdhWalletLeaf.v1"), w, keccak256(abi.encodePacked(w)), 90000, 90000, 1)
            );
        }
        WalletTdhReader.Proofs memory daily;
        daily.meta = cpVm.parseJsonBytes(historyJson, string.concat(path, "meta"));
        daily.day = cpVm.parseJsonBytes(historyJson, string.concat(path, "tdhDay"));
        daily.standing = WalletTdhReader.Standing(keccak256(abi.encodePacked(wallets[2])), 90000, 90000, 1);
        daily.index = 2;
        daily.siblings = new bytes32[](3);
        daily.siblings[0] = leaves[3];
        daily.siblings[1] = Outbox.node(leaves[0], leaves[1]);
        daily.siblings[2] = Outbox.node(leaves[4], leaves[5]);
        if (failure != bytes4(0)) cpVm.expectRevert(failure);
        demo.record(roots[index], height, nic, rep, daily);
    }

    function testPublicHistoricalRead() public {
        batch(432, 437);
        batch(432, 437);
        require(receiver.height() == 13);
        batch(438, 443);
        batch(444, 449);
        batch(450, 455);
        receiver.openRoster(20788, rosterAt(1));
        batch(456, 461);
        publish(32, CheckpointReplay.UnknownCheckpoint.selector);
        batch(462, 464);
        publish(32, 0);
        publish(32, SepoliaStandingDemo.WrongExample.selector);
        publish(34, CheckpointReplay.UnknownCheckpoint.selector);
        batch(465, 466);
        publish(34, 0);
        SepoliaStandingDemo.Snapshot memory first = demo.snapshot(32);
        SepoliaStandingDemo.Snapshot memory last = demo.snapshot(34);
        require(
            first.principal == last.principal && first.principal == cpVm.parseJsonBytes32(historyJson, ".principal")
        );
        require(first.nic == 31 && first.meetsNic31 && last.nic == 30 && !last.meetsNic31);
        require(first.rep == 17 && last.rep == 17 && first.meetsRep17 && last.meetsRep17);
        require(first.walletTDH == 90000 && last.walletTDH == 90000 && last.groupTDH == 90000);
        require(first.sourceTime + 2 hours == last.sourceTime && demo.APPLIED_DAY() == 20772);
    }
}
