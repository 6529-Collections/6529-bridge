// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Eligibility} from "../../src/r19/Eligibility.sol";
import {IdentityReader} from "../../src/r19/IdentityReader.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {EligibilityClient} from "./EligibilityClient.sol";

contract EligibilityTest is EligibilityClient {
    event log_named_uint(string key, uint256 val);

    function testOneClaimPerPrincipal() external {
        string memory json = vectors();
        Point memory p = start(json);
        Eligibility app = campaign("admission", 0, 100, 0);
        IdentityReader.Proofs memory a = proofs(json, p, "A", "nic");
        IdentityReader.Proofs memory b = proofs(json, p, "B", "nic");

        bytes memory data = abi.encodeCall(app.claim, (p.root, p.height, a));
        uint256 zeros;
        for (uint256 i; i < data.length; ++i) {
            if (data[i] == 0) ++zeros;
        }
        vm.prank(account("A"));
        uint256 before = gasleft();
        app.claim(p.root, p.height, a);
        uint256 used = before - gasleft();
        emit log_named_uint("claim calldata bytes", data.length);
        emit log_named_uint("claim zero bytes", zeros);
        emit log_named_uint("claim execution gas", used);

        vm.expectRevert(Eligibility.AlreadyClaimed.selector);
        vm.prank(account("B"));
        app.claim(p.root, p.height, b);
        require(app.claimedBy(PRINCIPAL_A) == account("A"));

        Eligibility second = campaign("attendance", 0, 100, 0);
        vm.prank(account("B"));
        second.claim(p.root, p.height, b);
        require(second.claimedBy(PRINCIPAL_A) == account("B"));
    }

    function testCallerAndScopeMustMatchProofs() external {
        string memory json = vectors();
        Point memory p = start(json);
        Eligibility rep = campaign("overall", ALL, 200, 0);
        Eligibility category = campaign("specific", CATEGORY, 125, 0);
        IdentityReader.Proofs memory total = proofs(json, p, "A", "rep");
        IdentityReader.Proofs memory part = proofs(json, p, "A", "category");

        vm.expectRevert(StateProof.WrongKey.selector);
        vm.prank(account("B"));
        rep.claim(p.root, p.height, total);
        vm.expectRevert(StateProof.WrongKey.selector);
        vm.prank(account("A"));
        category.claim(p.root, p.height, total);
        vm.expectRevert(StateProof.WrongKey.selector);
        vm.prank(account("A"));
        rep.claim(p.root, p.height, part);
        vm.prank(account("A"));
        rep.claim(p.root, p.height, total);
        vm.prank(account("A"));
        category.claim(p.root, p.height, part);
        require(rep.claimedBy(PRINCIPAL_A) == account("A") && category.claimedBy(PRINCIPAL_A) == account("A"));
    }

    function testInitialSnapshotSurvivesRatingChangeAndRemoval() external {
        string memory json = vectors();
        Point memory first = start(json);
        Eligibility past = campaign("snapshot", 0, 100, first.root);
        Eligibility live = campaign("current", 0, 100, 0);
        IdentityReader.Proofs memory original = proofs(json, first, "B", "nic");
        Point memory changed = advance(json, "changed");
        IdentityReader.Proofs memory reduced = proofs(json, changed, "B", "nic");

        address wallet = account("B");
        (IdentityReader.Result memory result, bool qualifies) =
            live.preview(wallet, changed.root, changed.height, reduced);
        require(!qualifies && result.present && result.total == -1 && result.principal == PRINCIPAL_A);
        vm.expectRevert(Eligibility.Ineligible.selector);
        vm.prank(wallet);
        live.claim(changed.root, changed.height, reduced);
        vm.expectRevert(IdentityReader.WrongSnapshot.selector);
        vm.prank(wallet);
        live.claim(first.root, first.height, original);
        vm.expectRevert(Eligibility.WrongSnapshot.selector);
        vm.prank(wallet);
        past.claim(changed.root, changed.height, reduced);

        Point memory removed = advance(json, "removed");
        IdentityReader.Proofs memory absent = proofs(json, removed, "B", "nic");
        (result, qualifies) = live.preview(wallet, removed.root, removed.height, absent);
        require(!qualifies && !result.bound);
        vm.expectRevert(Eligibility.Ineligible.selector);
        vm.prank(wallet);
        live.claim(removed.root, removed.height, absent);
        (result, qualifies) = past.preview(wallet, first.root, first.height, original);
        require(qualifies && result.total == 100 && result.height == first.height);
        vm.prank(wallet);
        past.claim(first.root, first.height, original);
        require(past.claimedBy(PRINCIPAL_A) == wallet && live.claimedBy(PRINCIPAL_A) == address(0));
    }

    function testRebindingFollowsPrincipalAndDistinguishesZeroFromAbsence() external {
        string memory json = vectors();
        Point memory first = start(json);
        Eligibility nic = campaign("current", 0, 0, 0);
        address wallet = account("B");
        IdentityReader.Proofs memory original = proofs(json, first, "B", "nic");
        vm.prank(wallet);
        nic.claim(first.root, first.height, original);
        advance(json, "changed");
        advance(json, "removed");
        Point memory p = advance(json, "rebound");
        IdentityReader.Proofs memory zero = proofs(json, p, "B", "nic");
        (IdentityReader.Result memory r, bool qualifies) = nic.preview(wallet, p.root, p.height, zero);
        require(qualifies && r.present && r.total == 0 && r.principal == PRINCIPAL_B);
        vm.prank(wallet);
        nic.claim(p.root, p.height, zero);
        require(nic.claimedBy(PRINCIPAL_A) == wallet && nic.claimedBy(PRINCIPAL_B) == wallet);

        IdentityReader.Proofs memory other = proofs(json, p, "C", "nic");
        vm.expectRevert(Eligibility.AlreadyClaimed.selector);
        vm.prank(account("C"));
        nic.claim(p.root, p.height, other);

        Eligibility rep = campaign("overall", ALL, 0, 0);
        IdentityReader.Proofs memory absent = proofs(json, p, "B", "rep");
        (r, qualifies) = rep.preview(wallet, p.root, p.height, absent);
        require(r.bound && !r.present && !qualifies);
        vm.expectRevert(Eligibility.Ineligible.selector);
        vm.prank(wallet);
        rep.claim(p.root, p.height, absent);
    }

    function testHeadOnlyRatingMustWaitForAcceptance() external {
        string memory json = vectors();
        start(json);
        Point memory head = point(json, "changed");
        IdentityReader.Proofs memory input = proofs(json, head, "A", "nic");
        input.rating = vm.parseJsonBytes(json, ".failures.headOnly.stateProof");
        Eligibility app = campaign("current", 0, -1, 0);
        vm.warp(head.time);
        vm.expectRevert(IdentityReader.WrongSnapshot.selector);
        vm.prank(account("A"));
        app.claim(head.root, head.height, input);
        advance(json, "changed");
        vm.prank(account("A"));
        app.claim(head.root, head.height, input);
        require(app.claimedBy(PRINCIPAL_A) == account("A"));
    }

    function testMixedAndIncompleteEvidenceAndSourceAge() external {
        string memory json = vectors();
        Point memory initial = start(json);
        Point memory p = advance(json, "changed");
        Eligibility live = campaign("current", 0, -1, 0);
        address wallet = account("A");
        IdentityReader.Proofs memory input = proofs(json, p, "A", "nic");
        bytes memory valid = input.rating;
        input.rating = proofs(json, initial, "A", "nic").rating;
        vm.expectRevert(StateProof.WrongBlock.selector);
        vm.prank(wallet);
        live.claim(p.root, p.height, input);
        input.rating = "";
        vm.expectRevert(StateProof.InvalidProof.selector);
        vm.prank(wallet);
        live.claim(p.root, p.height, input);
        input.rating = valid;
        vm.warp(p.time + AGE);
        (, bool qualifies) = live.preview(wallet, p.root, p.height, input);
        require(qualifies);
        vm.warp(p.time + AGE + 1);
        vm.expectRevert(IdentityReader.StaleSnapshot.selector);
        vm.prank(wallet);
        live.claim(p.root, p.height, input);
        require(live.claimedBy(PRINCIPAL_A) == address(0));
    }

    function testInactivePrincipalCannotClaimWithPresentZero() external {
        string memory json = vectors();
        start(json);
        Point memory p = advance(json, "limits");
        Eligibility app = campaign("current", 0, 0, 0);
        IdentityReader.Proofs memory input = proofs(json, p, "B", "nic");
        (IdentityReader.Result memory r, bool qualifies) = app.preview(account("B"), p.root, p.height, input);
        require(!qualifies && r.status == 3 && r.present && r.total == 0);
        vm.expectRevert(Eligibility.Ineligible.selector);
        vm.prank(account("B"));
        app.claim(p.root, p.height, input);
    }

    function testTwoObserversReproduceEachResult() external {
        string memory json = vectors();
        Point memory initial = start(json);
        Eligibility past = campaign("snapshot", 0, 100, initial.root);
        Eligibility live = campaign("current", 0, 100, 0);
        compare(live, initial, proofs(json, initial, "B", "nic"), true);
        Point memory p = advance(json, "changed");
        compare(live, p, proofs(json, p, "B", "nic"), false);
        p = advance(json, "removed");
        compare(live, p, proofs(json, p, "B", "nic"), false);
        p = advance(json, "rebound");
        compare(live, p, proofs(json, p, "B", "nic"), false);
        compare(past, initial, proofs(json, initial, "B", "nic"), true);
    }

    function compare(Eligibility app, Point memory p, IdentityReader.Proofs memory input, bool expected) internal {
        vm.prank(account("C"));
        (IdentityReader.Result memory first, bool x) = app.preview(account("B"), p.root, p.height, input);
        vm.prank(account("D"));
        (IdentityReader.Result memory second, bool y) = app.preview(account("B"), p.root, p.height, input);
        require(x == expected && y == expected && keccak256(abi.encode(first)) == keccak256(abi.encode(second)));
        require(
            first.height == p.height && first.sourceTime == p.time && first.ruleVersion == 19
                && first.blockRoot == p.root
        );
    }

    function testPolicyRequiresOneTimeModeAndSupportedMatter() external {
        Point memory p = start(vectors());
        vm.expectRevert(Eligibility.InvalidPolicy.selector);
        new Eligibility(reader, "both", 2, 0, 0, p.root, AGE);
        vm.expectRevert(Eligibility.InvalidPolicy.selector);
        new Eligibility(reader, "neither", 2, 0, 0, 0, 0);
        vm.expectRevert(Eligibility.InvalidPolicy.selector);
        new Eligibility(reader, "mixed", 2, ALL, 0, 0, AGE);
        vm.expectRevert(Eligibility.InvalidPolicy.selector);
        new Eligibility(reader, "unsupported", 3, 0, 0, 0, AGE);
    }
}
