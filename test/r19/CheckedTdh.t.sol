// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox as List} from "../../src/Outbox.sol";
import {WalletTdhReader as Reader} from "../../src/r19/WalletTdhReader.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {CheckedScheduleFixture} from "./CheckedScheduleFixture.sol";
import {CheckpointReplay} from "./CheckpointReplay.sol";

/// The signed Rule 19 segment starts after the synthetic TDH days were applied.
/// It carries the last export forward. The wallet list has six singleton clusters.
contract CheckedTdhTest is CheckedScheduleFixture {
    uint32 private constant APPLIED_DAY = 20772;
    uint64 private constant RELAY_AGE = 8 hours + 12 seconds;
    Reader private reader;
    bytes32 private root32;

    function setUp() public {
        loadCheckedHistory();
        reader = new Reader(replay, replay.NETWORK());
        replayThroughSlot(456);
        root32 = replay.head();
        replayThroughSlot(463);
    }

    // Reproduce chain-block::testing::tdh_lists_of, ordered by wallet.
    // The last pair advances unchanged through the odd three-node level.
    function opening() private view returns (Reader.Query memory q, Reader.Proofs memory p) {
        string memory json = historyJson;
        address[] memory wallets = abi.decode(cpVm.parseJson(json, ".wallets"), (address[]));
        require(wallets.length == 6);
        for (uint256 i = 1; i < wallets.length; ++i) {
            for (uint256 j = i; j > 0 && wallets[j] < wallets[j - 1]; --j) {
                (wallets[j], wallets[j - 1]) = (wallets[j - 1], wallets[j]);
            }
        }
        bytes32[6] memory leaves;
        for (uint256 i; i < 6; ++i) {
            address wallet = wallets[i];
            require(i == 0 || wallets[i - 1] < wallet);
            leaves[i] = keccak256(
                abi.encode(
                    keccak256("6529.TdhWalletLeaf.v1"), wallet, keccak256(abi.encodePacked(wallet)), 90_000, 90_000, 1
                )
            );
        }
        // tdh_day_with uses the default TDH rule ID and boundary (both zero).
        q = Reader.Query(root32, 32, APPLIED_DAY, bytes32(0), wallets[4]);
        p.meta = cpVm.parseJsonBytes(json, ".blocks[24].proofs.meta");
        p.day = cpVm.parseJsonBytes(json, ".blocks[24].proofs.tdhDay");
        p.standing = Reader.Standing(keccak256(abi.encodePacked(q.wallet)), 90_000, 90_000, 1);
        p.index = 4;
        p.siblings = new bytes32[](2);
        p.siblings[0] = leaves[5];
        p.siblings[1] = List.node(List.node(leaves[0], leaves[1]), List.node(leaves[2], leaves[3]));
    }

    function testWalletExportRequiresAcceptedCheckpoint() external {
        (Reader.Query memory q, Reader.Proofs memory p) = opening();
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        reader.historical(q, p);
        replayThroughSlot(464);
        require(replay.latest(reader.network()) == root32);
        CheckpointReplay.Observation memory source = replay.details(root32);
        Reader.Result memory r = reader.current(q, p, RELAY_AGE);
        require(r.query.height == 32 && r.query.blockRoot == root32 && source.version == 19);
        require(r.sourceTime == source.nativeTime / 1000 && source.finalAt == r.sourceTime + RELAY_AGE);
        require(r.query.cycle == APPLIED_DAY && r.query.tdhRuleId == 0 && r.boundary == 0);
        require(r.tdhExportHash != 0 && r.tdhExportHash == source.exportHash);
        require(r.query.wallet == q.wallet && r.standing.walletTDH == 90_000);
        require(r.standing.cid == keccak256(abi.encodePacked(q.wallet)));
        require(r.standing.identityTDH == 90_000 && r.standing.walletCount == 1);

        // A fresh checkpoint can still carry an older applied day.
        q.cycle = uint32(r.sourceTime / 1 days);
        require(q.cycle == 20788);
        cpVm.expectRevert(Reader.WrongCycle.selector);
        reader.current(q, p, RELAY_AGE);
        q.cycle = APPLIED_DAY;
        cpVm.expectRevert(Reader.StaleSnapshot.selector);
        reader.current(q, p, RELAY_AGE - 1);
        q.tdhRuleId = bytes32(uint256(1));
        cpVm.expectRevert(Reader.WrongExport.selector);
        reader.historical(q, p);
        q.tdhRuleId = 0;
        q.wallet = address(0);
        cpVm.expectRevert(Reader.WrongWallet.selector);
        reader.historical(q, p);
        q.wallet = r.query.wallet;
        p.standing.walletCount = 2;
        cpVm.expectRevert(Reader.WrongWallet.selector);
        reader.historical(q, p);
    }

    function testUnchangedExportStillNeedsProofAtNewRoot() external {
        (Reader.Query memory q, Reader.Proofs memory p) = opening();
        replayThroughSlot(466);
        bytes32 next = replay.latest(reader.network());
        require(next != root32 && replay.details(next).exportHash == replay.details(root32).exportHash);
        cpVm.expectRevert(Reader.WrongSnapshot.selector);
        reader.current(q, p, RELAY_AGE);
        require(reader.historical(q, p).standing.walletTDH == 90_000);
        q.blockRoot = next;
        q.height = 34;
        cpVm.expectRevert(StateProof.WrongBlock.selector);
        reader.current(q, p, RELAY_AGE);
        p.meta = cpVm.parseJsonBytes(historyJson, ".blocks[26].proofs.meta");
        cpVm.expectRevert(StateProof.WrongBlock.selector);
        reader.current(q, p, RELAY_AGE);
        p.day = cpVm.parseJsonBytes(historyJson, ".blocks[26].proofs.tdhDay");
        require(reader.current(q, p, RELAY_AGE).standing.walletTDH == 90_000);
    }
}
