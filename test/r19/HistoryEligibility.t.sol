// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointFixture} from "./CheckpointFixture.sol";
import {CheckpointReplay} from "./CheckpointReplay.sol";
import {Eligibility} from "../../src/r19/Eligibility.sol";
import {IdentityReader} from "../../src/r19/IdentityReader.sol";
import {StateProof} from "../../src/r19/StateProof.sol";

/// Exercise the application with proofs from the signed FFG history itself.
/// The local replay starts from a synthetic anchor, schedule and roster.
/// It relies on the validators for execution and assumes this branch was
/// selected. The exporter seeds identity updates without transaction
/// admission. Foundry supplies msg.sender in place of wallet signatures.
contract HistoryEligibilityTest is CheckpointFixture {
    address private constant A = 0x1111111111111111111111111111111111111111;
    address private constant B = 0x2222222222222222222222222222222222222222;
    bytes32 private constant P = bytes32(type(uint256).max / 255 * 0xaa);
    bytes32 private constant Q = bytes32(type(uint256).max / 255 * 0xbb);
    bytes32 private constant ALL = bytes32(type(uint256).max);

    // Local policy covers the eight-hour finality lag, two-hour checkpoint
    // interval and twelve-second relay delay of this test clock.
    uint64 private constant MAX_AGE = 10 hours + 12 seconds;
    IdentityReader private reader;
    Eligibility private nic;

    function setUp() public {
        loadHistory();
        reader = new IdentityReader(replay, replay.NETWORK());
        nic = new Eligibility(reader, "entry", 2, 0, 100, 0, MAX_AGE);
    }

    function witnesses(uint64 height, string memory binding, string memory principal, string memory rating)
        private
        view
        returns (IdentityReader.Proofs memory input)
    {
        string memory path = string.concat(".blocks[", cpVm.toString(height - 1), "].identity.");
        string memory json = historyJson;
        input.binding = cpVm.parseJsonBytes(json, string.concat(path, binding));
        if (bytes(principal).length != 0) {
            input.principal = cpVm.parseJsonBytes(json, string.concat(path, principal));
            input.rating = cpVm.parseJsonBytes(json, string.concat(path, rating));
        }
    }

    function testOnlyOneWalletCanUseFinalizedNic() external {
        IdentityReader.Proofs memory a = witnesses(4, "bindingA", "principalA", "nicA");
        IdentityReader.Proofs memory b = witnesses(4, "bindingB", "principalA", "nicA");
        replayTo(4);
        bytes32 root = replay.head();
        replayTo(8);
        (, bytes32 justified) = replay.current();
        require(justified == root);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        cpVm.prank(A);
        nic.claim(root, 4, a);

        replayTo(12);
        require(replay.latest(reader.network()) == root);
        (IdentityReader.Result memory r, bool eligible) = nic.preview(A, root, 4, a);
        require(eligible && r.principal == P && r.status == 1 && r.total == 100 && r.count == 1);
        require(r.height == 4 && r.ruleVersion == 19 && r.blockRoot == root);
        require(r.sourceTime == replay.START() / 1000 + 4 hours && r.boundCycle == 1);

        cpVm.expectRevert(StateProof.WrongKey.selector);
        cpVm.prank(B);
        nic.claim(root, 4, a);
        cpVm.prank(A);
        nic.claim(root, 4, a);

        (r, eligible) = nic.preview(B, root, 4, b);
        require(eligible && r.principal == P);
        cpVm.expectRevert(Eligibility.AlreadyClaimed.selector);
        cpVm.prank(B);
        nic.claim(root, 4, b);
        require(nic.claimedBy(P) == A);
    }

    function testRatingChangeRemovalAndRebindingAtFinalizedHeights() external {
        replayTo(6);
        bytes32 changed = replay.head();
        IdentityReader.Proofs memory update = witnesses(6, "bindingB", "principalA", "nicA");
        replayTo(12);
        bytes32 initial = replay.latest(reader.network());
        IdentityReader.Proofs memory old = witnesses(4, "bindingB", "principalA", "nicA");
        Eligibility snapshot = new Eligibility(reader, "archive", 2, 0, 100, initial, 0);
        (IdentityReader.Result memory r, bool eligible) = nic.preview(B, initial, 4, old);
        require(eligible && r.total == 100);
        cpVm.expectRevert(IdentityReader.WrongSnapshot.selector);
        nic.preview(B, changed, 6, update);

        replayTo(14);
        (r, eligible) = nic.preview(B, changed, 6, update);
        require(!eligible && r.principal == P && r.present && r.total == -1);
        cpVm.expectRevert(Eligibility.Ineligible.selector);
        cpVm.prank(B);
        nic.claim(changed, 6, update);

        update.rating = old.rating;
        cpVm.expectRevert(StateProof.WrongBlock.selector);
        nic.preview(B, changed, 6, update);
        cpVm.expectRevert(IdentityReader.WrongSnapshot.selector);
        nic.preview(B, initial, 4, old);

        replayTo(16);
        (r, eligible) = nic.preview(B, replay.latest(reader.network()), 8, witnesses(8, "bindingB", "", ""));
        require(!eligible && !r.bound && !r.present);

        replayTo(18);
        (r, eligible) =
            nic.preview(B, replay.latest(reader.network()), 10, witnesses(10, "bindingB", "principalB", "nicB"));
        require(!eligible && r.bound && r.principal == Q && r.boundCycle == 2 && r.present && r.total == 0);
        (r, eligible) = snapshot.preview(B, initial, 4, old);
        require(eligible && r.principal == P && r.total == 100);
    }

    function testRepClosesDuringFinalityDelayAndReopensAfterHandover() external {
        Eligibility rep = new Eligibility(reader, "discussion", 1, ALL, 200, 0, MAX_AGE);
        replayTo(18);
        bytes32 last = replay.latest(reader.network());
        IdentityReader.Proofs memory beforeDelay = witnesses(10, "bindingA", "principalA", "repA");
        (IdentityReader.Result memory r, bool eligible) = rep.preview(A, last, 10, beforeDelay);
        require(eligible && r.principal == P && r.total == 200 && r.count == 2);

        // No votes in blocks 17 through 22. The head advances, but a fresh
        // signed header alone cannot replace the stale finalized snapshot.
        replayTo(20);
        (, eligible) = rep.preview(A, last, 10, beforeDelay);
        require(eligible);
        replayTo(22);
        bytes32 next = replay.head();
        IdentityReader.Proofs memory afterDelay = witnesses(22, "bindingA", "principalA", "repA");
        require(replay.latest(reader.network()) == last);
        cpVm.expectRevert(IdentityReader.StaleSnapshot.selector);
        cpVm.prank(A);
        rep.claim(last, 10, beforeDelay);
        cpVm.expectRevert(IdentityReader.WrongSnapshot.selector);
        cpVm.prank(A);
        rep.claim(next, 22, afterDelay);

        replayTo(26);
        (, bytes32 justified) = replay.current();
        require(justified == next && replay.latest(reader.network()) == last);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        reader.historical(next, 22, A, 1, ALL, afterDelay);
        require(rep.claimedBy(P) == address(0));

        replayTo(30);
        require(replay.latest(reader.network()) == next);
        (r, eligible) = rep.preview(A, next, 22, afterDelay);
        require(eligible && r.principal == P && r.total == 200 && r.count == 2);
        cpVm.prank(A);
        rep.claim(next, 22, afterDelay);
        require(rep.claimedBy(P) == A);
    }

    function testLateRelayCannotRefreshOldEvidence() external {
        Eligibility rep = new Eligibility(reader, "discussion", 1, ALL, 200, 0, MAX_AGE);
        replayTo(11);
        uint64 arrival = replay.START() / 1000 + 18 hours + 12 seconds;
        cpVm.warp(arrival);
        replayTo(12);
        bytes32 late = replay.latest(reader.network());
        (,, uint64 height, uint64 sourceTime, uint64 finalAt) = replay.checkpoint(late);
        require(height == 4 && finalAt == arrival && sourceTime + MAX_AGE < finalAt);
        IdentityReader.Proofs memory old = witnesses(4, "bindingA", "principalA", "repA");
        require(reader.historical(late, 4, A, 1, ALL, old).total == 200);
        cpVm.expectRevert(IdentityReader.StaleSnapshot.selector);
        cpVm.prank(A);
        rep.claim(late, 4, old);

        replayTo(18);
        bytes32 latest = replay.latest(reader.network());
        IdentityReader.Proofs memory fresh = witnesses(10, "bindingA", "principalA", "repA");
        bytes memory rating = fresh.rating;
        delete fresh.rating;
        cpVm.expectRevert(StateProof.InvalidProof.selector);
        cpVm.prank(A);
        rep.claim(latest, 10, fresh);
        require(rep.claimedBy(P) == address(0));

        fresh.rating = rating;
        cpVm.prank(A);
        rep.claim(latest, 10, fresh);
        require(rep.claimedBy(P) == A);
    }
}
