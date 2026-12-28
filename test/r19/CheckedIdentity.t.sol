// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckedScheduleFixture} from "./CheckedScheduleFixture.sol";
import {CheckpointReplay} from "./CheckpointReplay.sol";
import {Eligibility} from "../../src/r19/Eligibility.sol";
import {IdentityReader} from "../../src/r19/IdentityReader.sol";
import {StateProof} from "../../src/r19/StateProof.sol";

interface CheckedIdentityVm {
    function expectEmit(address emitter) external;
}

/// Only the schedule-checked history supplies these roots and witnesses.
/// The native validator executes signed identity and rating transactions.
/// The replay trusts the profile's starting pins, branch and execution.
/// Foundry supplies the Ethereum caller.
contract CheckedIdentityTest is CheckedScheduleFixture {
    // Eight hours to finalize, a two-hour checkpoint interval and 12 seconds in transit.
    uint64 private constant MAX_AGE = 10 hours + 12 seconds;
    IdentityReader private reader;
    Eligibility private nic;
    address private wallet;
    bytes32 private principal;

    function setUp() public {
        loadCheckedHistory();
        replayThroughSlot(435);
        reader = new IdentityReader(replay, replay.NETWORK());
        nic = new Eligibility(reader, "checked entry", 2, 0, 31, 0, MAX_AGE);
        wallet = abi.decode(cpVm.parseJson(historyJson, ".wallet"), (address));
        // Principal = ObjectId(IDENTITY_CREATE transaction ID, 0, PRINCIPAL).
        bytes32 txId = paidTransaction(433, 0);
        principal = keccak256(abi.encode(keccak256("6529.ObjectId.v1"), txId, uint32(0), uint16(0x0101)));
        require(principal == cpVm.parseJsonBytes32(historyJson, ".principal"));
        paidTransaction(433, 1);
        paidTransaction(434, 0);
        paidTransaction(435, 0);
    }

    function paidTransaction(uint64 slot, uint256 index) private view returns (bytes32) {
        CheckpointReplay.Transaction memory item = frameAt(slot).txs[index];
        require(item.signatures.length > 4 && item.code == 0 && item.feePaid > 0 && item.ruUsed > 0);
        return item.id;
    }

    function proofs(uint64 slot, string memory rating) private view returns (IdentityReader.Proofs memory p) {
        string memory path = string.concat(".blocks[", cpVm.toString(slot - replay.firstSlot()), "].proofs.");
        string memory json = historyJson;
        p.binding = cpVm.parseJsonBytes(json, string.concat(path, "binding"));
        p.principal = cpVm.parseJsonBytes(json, string.concat(path, "principal"));
        p.rating = cpVm.parseJsonBytes(json, string.concat(path, rating));
    }

    /// Local forge script. Preview a single campaign against two successive
    /// finalized checkpoints, without consuming an entitlement.
    function run(string calldata rating, int128 threshold)
        external
        returns (
            bytes32 principalId,
            uint64 firstHeight,
            int128 firstRating,
            bool firstEligible,
            uint64 updatedHeight,
            int128 updatedRating,
            bool updatedEligible
        )
    {
        bytes32 name = keccak256(bytes(rating));
        bool isNic = name == keccak256("nic");
        require(isNic || name == keccak256("rep"), "Choose nic or rep");
        Eligibility app = new Eligibility(
            reader,
            "checked preview",
            isNic ? 2 : 1,
            isNic ? bytes32(0) : bytes32(type(uint256).max),
            threshold,
            0,
            MAX_AGE
        );
        (firstHeight, firstRating, firstEligible) = preview(app, 456, rating);
        (updatedHeight, updatedRating, updatedEligible) = preview(app, 458, rating);
        principalId = principal;
    }

    function preview(Eligibility app, uint64 slot, string memory rating)
        private
        returns (uint64 height, int128 total, bool eligible)
    {
        replayThroughSlot(slot + 8);
        bytes32 root = replay.latest(reader.network());
        (,, height,,) = replay.checkpoint(root);
        (IdentityReader.Result memory r, bool qualifies) = app.preview(wallet, root, height, proofs(slot, rating));
        require(r.principal == principal && r.present, "Missing standing");
        return (r.height, r.total, qualifies);
    }

    function testClaimRequiresFinalizedCreationAndRating() external {
        replayThroughSlot(456);
        bytes32 root = replay.head();
        require(replay.height() == 32);
        IdentityReader.Proofs memory p = proofs(456, "nic");
        Eligibility archive = new Eligibility(reader, "checked snapshot", 2, 0, 31, root, 0);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        cpVm.prank(wallet);
        archive.claim(root, 32, p);

        replayThroughSlot(460);
        (, bytes32 justified) = replay.current();
        require(justified == root);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        cpVm.prank(wallet);
        archive.claim(root, 32, p);
        require(archive.claimedBy(principal) == address(0));

        replayThroughSlot(464);
        require(replay.latest(reader.network()) == root);
        (IdentityReader.Result memory r, bool qualifies) = nic.preview(wallet, root, 32, p);
        require(qualifies && r.principal == principal && r.kind == 1 && r.status == 1);
        require(r.bound && r.present && r.total == 31 && r.count == 1);
        require(r.height == 32 && r.ruleVersion == 19 && r.blockRoot == root);
        require(r.sourceTime == (replay.START() + 456 * replay.SLOT()) / 1000);

        cpVm.prank(wallet);
        archive.claim(root, 32, p);
        CheckedIdentityVm(address(cpVm)).expectEmit(address(nic));
        emit Eligibility.Claimed("checked entry", principal, wallet, root, 32, r.sourceTime);
        cpVm.prank(wallet);
        nic.claim(root, 32, p);
        require(nic.claimedBy(principal) == wallet && archive.claimedBy(principal) == wallet);
        cpVm.expectRevert(Eligibility.AlreadyClaimed.selector);
        cpVm.prank(wallet);
        nic.claim(root, 32, p);
    }

    function testIncludedRatingCannotReplaceCurrentUntilFinal() external {
        replayThroughSlot(458);
        paidTransaction(457, 0);
        bytes32 updated = replay.head();
        require(replay.height() == 34);
        IdentityReader.Proofs memory old = proofs(456, "nic");
        IdentityReader.Proofs memory next = proofs(458, "nic");

        replayThroughSlot(464);
        bytes32 first = replay.latest(reader.network());
        (IdentityReader.Result memory r, bool qualifies) = nic.preview(wallet, first, 32, old);
        require(qualifies && r.total == 31);
        cpVm.expectRevert(IdentityReader.WrongSnapshot.selector);
        nic.preview(wallet, updated, 34, next);

        replayThroughSlot(466);
        require(replay.latest(reader.network()) == updated);
        (r, qualifies) = nic.preview(wallet, updated, 34, next);
        require(!qualifies && r.principal == principal && r.present && r.total == 30 && r.count == 1);
        cpVm.expectRevert(Eligibility.Ineligible.selector);
        cpVm.prank(wallet);
        nic.claim(updated, 34, next);
        cpVm.expectRevert(IdentityReader.WrongSnapshot.selector);
        cpVm.prank(wallet);
        nic.claim(first, 32, old);
        next.rating = old.rating;
        cpVm.expectRevert(StateProof.WrongBlock.selector);
        cpVm.prank(wallet);
        nic.claim(updated, 34, next);
        require(nic.claimedBy(principal) == address(0));

        Eligibility archive = new Eligibility(reader, "checked snapshot", 2, 0, 31, first, 0);
        cpVm.prank(wallet);
        archive.claim(first, 32, old);
        require(archive.claimedBy(principal) == wallet);
    }

    function testOnlyRatedWalletCanClaimAggregateRep() external {
        replayThroughSlot(464);
        bytes32 root = replay.latest(reader.network());
        Eligibility rep = new Eligibility(reader, "checked REP", 1, bytes32(type(uint256).max), 17, 0, MAX_AGE);
        IdentityReader.Proofs memory p = proofs(456, "rep");
        address other = abi.decode(cpVm.parseJson(historyJson, ".walletB"), (address));
        cpVm.expectRevert(StateProof.WrongKey.selector);
        cpVm.prank(other);
        rep.claim(root, 32, p);

        // The rating author can prove its own identity, but the rating
        // belongs to the target principal.
        IdentityReader.Proofs memory author;
        author.binding = cpVm.parseJsonBytes(historyJson, ".blocks[24].proofs.bindingB");
        author.principal = cpVm.parseJsonBytes(historyJson, ".blocks[24].proofs.principalB");
        author.rating = p.rating;
        cpVm.expectRevert(StateProof.WrongKey.selector);
        cpVm.prank(other);
        rep.claim(root, 32, author);

        address absent = abi.decode(cpVm.parseJson(historyJson, ".absentWallet"), (address));
        IdentityReader.Proofs memory missing;
        missing.binding = cpVm.parseJsonBytes(historyJson, ".blocks[24].proofs.absent");
        (IdentityReader.Result memory r, bool qualifies) = rep.preview(absent, root, 32, missing);
        require(!r.bound && !qualifies);
        cpVm.expectRevert(Eligibility.Ineligible.selector);
        cpVm.prank(absent);
        rep.claim(root, 32, missing);

        (r, qualifies) = rep.preview(wallet, root, 32, p);
        require(qualifies && r.principal == principal && r.total == 17 && r.count == 1);
        cpVm.prank(wallet);
        rep.claim(root, 32, p);
        require(rep.claimedBy(principal) == wallet);
    }
}
