// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Eligibility} from "../../src/r19/Eligibility.sol";
import {IdentityReader} from "../../src/r19/IdentityReader.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {WalletTdhReader as Tdh} from "../../src/r19/WalletTdhReader.sol";
import {Outbox as List} from "../../src/Outbox.sol";
import {EligibilityClient, EligibilityVm} from "./EligibilityClient.sol";
import {IdentityCheckpoints} from "./IdentityCheckpoints.sol";

interface ConsumerStep {
    function step(uint8 transition, uint8 subject, uint8 evidence, uint8 time) external;
}

/// Only step mutates the model. Neither the fixture client nor direct pin writes are fuzz targets.
abstract contract ConsumerTargets {
    struct FuzzSelector {
        address addr;
        bytes4[] selectors;
    }

    address internal handler;

    function targetContracts() external view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = handler;
    }

    function targetSelectors() external view returns (FuzzSelector[] memory picks) {
        picks = new FuzzSelector[](1);
        bytes4[] memory choices = new bytes4[](1);
        choices[0] = ConsumerStep.step.selector;
        picks[0] = FuzzSelector(handler, choices);
    }

    // Empty optional discovery lists keep Forge from probing unknown selectors.
    struct FuzzArtifactSelector {
        string artifact;
        bytes4[] selectors;
    }

    struct FuzzInterface {
        address addr;
        string[] artifacts;
    }

    function targetArtifactSelectors() external pure returns (FuzzArtifactSelector[] memory) {
        return new FuzzArtifactSelector[](0);
    }

    function targetArtifacts() external pure returns (string[] memory) {
        return new string[](0);
    }

    function excludeArtifacts() external pure returns (string[] memory) {
        return new string[](0);
    }

    function targetSenders() external pure returns (address[] memory) {
        return new address[](0);
    }

    function excludeSenders() external pure returns (address[] memory) {
        return new address[](0);
    }

    function excludeContracts() external pure returns (address[] memory) {
        return new address[](0);
    }

    function targetInterfaces() external pure returns (FuzzInterface[] memory) {
        return new FuzzInterface[](0);
    }

    function excludeSelectors() external pure returns (FuzzSelector[] memory) {
        return new FuzzSelector[](0);
    }
}

/// Public synthetic proofs. Pins replace finality only. The expected facts below
/// describe the exported fixture independently of the result returned by the reader.
contract IdentitySequence is EligibilityClient, ConsumerStep {
    Point[5] private points;
    IdentityReader.Proofs[3][5] private nic;
    bytes[5] private absentRep;
    Eligibility private fixedApp;
    Eligibility private live;
    Eligibility private rep;
    address[3] private wallets;
    address private fixedWinner;
    mapping(bytes32 => address) private winners;
    uint8 private head;
    uint8 private actor;
    uint8 private witness;
    uint8 private variant;

    constructor() {
        string memory json = vectors();
        points[0] = start(json);
        points[1] = point(json, "changed");
        points[2] = point(json, "removed");
        points[3] = point(json, "rebound");
        points[4] = point(json, "limits");
        fixedApp = campaign("snapshot", 0, 100, points[0].root);
        live = campaign("live", 0, 0, 0);
        rep = campaign("rep", ALL, 0, 0);
        wallets = [account("A"), account("B"), account("C")];
        for (uint256 i; i < 5; ++i) {
            nic[i][0] = proofs(json, points[i], "A", "nic");
            nic[i][1] = proofs(json, points[i], "B", "nic");
            nic[i][2] = proofs(json, points[i], "C", "nic");
            absentRep[i] = proofs(json, points[i], "C", "rep").rating;
        }
    }

    // Accept only the next pin. Observe at both sides of the inclusive age
    // limit without ever moving the destination clock backwards.
    function step(uint8 transition, uint8 subject, uint8 evidence, uint8 time) external {
        if (transition % 8 == 1 && head < 4) {
            Point storage next = points[++head];
            vm.warp(time % 4 == 3 ? next.time - 1 : next.time + time / 4);
            checkpoints.accept(next.network, next.root, next.height, next.time);
        }
        uint64 t = points[head].time;
        uint64 requested = time % 4 == 0 ? t : time % 4 == 1 ? t + AGE : time % 4 == 2 ? t + AGE + 1 : t - 1;
        if (requested > block.timestamp) vm.warp(requested);
        actor = subject % 3;
        witness = evidence % 2 == 0 ? head : evidence % 5;
        variant = evidence / 5 % 4;
        if (transition % 4 == 2) _claim(false, subject >= 192);
        if (transition % 4 == 3) _claim(true, subject >= 192);
    }

    // A always belongs to principal A and C to B. Wallet B leaves A, then joins B.
    function _principal(uint8 i, uint8 wallet) private pure returns (bytes32) {
        if (wallet == 1 && i == 2) return 0;
        if (wallet == 0 || (wallet == 1 && i < 2)) return PRINCIPAL_A;
        return PRINCIPAL_B;
    }

    function _fresh() private view returns (bool) {
        uint64 t = points[head].time;
        return block.timestamp >= t && block.timestamp <= t + AGE;
    }

    function _eligible(bytes32 id) private view returns (bool) {
        if (id == PRINCIPAL_A) return head == 0 || head == 4;
        return id == PRINCIPAL_B && head != 4;
    }

    function _claim(bool historical, bool wrongSender) private {
        Eligibility app = historical ? fixedApp : live;
        uint8 i = historical && variant != 3 ? 0 : witness;
        Point storage p = points[i];
        bytes32 id = _principal(i, actor);
        address sender = wallets[wrongSender ? (actor + 1) % 3 : actor];
        bytes4 failure;
        if (historical && i != 0) failure = Eligibility.WrongSnapshot.selector;
        else if (!historical && i != head) failure = IdentityReader.WrongSnapshot.selector;
        else if (wrongSender) failure = StateProof.WrongKey.selector;
        else if (!historical && !_fresh()) failure = IdentityReader.StaleSnapshot.selector;
        else if (historical ? id != PRINCIPAL_A : !_eligible(id)) failure = Eligibility.Ineligible.selector;
        else if ((historical ? fixedWinner : winners[id]) != address(0)) failure = Eligibility.AlreadyClaimed.selector;

        bytes memory callData = abi.encodeCall(app.claim, (p.root, p.height, nic[i][actor]));
        vm.prank(sender);
        (bool ok, bytes memory data) = address(app).call(callData);
        if (failure != 0) {
            require(!ok && data.length == 4 && bytes4(data) == failure, "claim rejection");
        } else {
            require(ok, "claim rejected");
            if (historical) fixedWinner = sender;
            else winners[id] = sender;
        }
    }

    function checkFixed() external view {
        Point storage p = points[0];
        (IdentityReader.Result memory r, bool ok) = fixedApp.preview(wallets[actor], p.root, p.height, nic[0][actor]);
        require(ok == (actor != 2) && r.principal == _principal(0, actor), "snapshot eligibility");
        require(
            r.blockRoot == p.root && r.height == p.height && r.total == (actor == 2 ? int128(0) : int128(100)),
            "snapshot facts"
        );
        require(
            fixedApp.claimedBy(PRINCIPAL_A) == fixedWinner && fixedApp.claimedBy(PRINCIPAL_B) == address(0),
            "snapshot ledger"
        );
    }

    function checkLedger() external view {
        require(live.claimedBy(PRINCIPAL_A) == winners[PRINCIPAL_A], "A ledger");
        require(live.claimedBy(PRINCIPAL_B) == winners[PRINCIPAL_B], "B ledger");
        require(live.claimedBy(0) == address(0), "unbound ledger");
        require(checkpoints.latest(points[0].network) == points[head].root, "head");
    }

    function checkPresence() external view {
        Point storage p = points[head];
        bytes32 id = _principal(head, actor);
        IdentityReader.Result memory r = reader.historical(p.root, p.height, wallets[actor], 2, 0, nic[head][actor]);
        require(r.principal == id && r.bound == (id != 0) && r.present == (id != 0), "binding");
        if (id == PRINCIPAL_B) {
            require(r.total == 0 && r.count == 2 && r.status == (head == 4 ? 3 : 1), "stored zero");
        } else if (id == PRINCIPAL_A) {
            int128 expected = head == 0 ? int128(100) : head == 4 ? type(int128).max : int128(-1);
            require(r.total == expected && r.count == (head == 4 ? type(uint64).max : 1), "signed rating");
        }
        if (!_fresh()) return;
        IdentityReader.Proofs memory missing = nic[head][2];
        missing.rating = absentRep[head];
        (IdentityReader.Result memory absent, bool ok) = rep.preview(wallets[2], p.root, p.height, missing);
        require(absent.bound && !absent.present && absent.principal == PRINCIPAL_B && !ok, "absent REP");
    }

    function checkCurrent() external view {
        Point storage p = points[witness];
        IdentityReader.Proofs memory input = nic[witness][actor];
        bytes4 failure;
        if (witness != head) {
            failure = IdentityReader.WrongSnapshot.selector;
        } else if (variant == 1 && input.rating.length != 0) {
            input.rating = nic[(head + 1) % 5][0].rating;
            failure = StateProof.WrongBlock.selector;
        } else if (variant == 2) {
            input.binding = "";
            failure = StateProof.InvalidProof.selector;
        } else if (!_fresh()) {
            failure = IdentityReader.StaleSnapshot.selector;
        }
        try live.preview(wallets[actor], p.root, p.height, input) returns (IdentityReader.Result memory r, bool ok) {
            bytes32 id = _principal(head, actor);
            require(
                failure == 0 && r.blockRoot == p.root && r.sourceTime == p.time && r.height == p.height, "live point"
            );
            require(r.principal == id && ok == _eligible(id), "live policy");
        } catch (bytes memory reason) {
            require(failure != 0 && reason.length == 4 && bytes4(reason) == failure, "live refusal");
        }
    }
}

contract IdentityConsumerTest is ConsumerTargets {
    IdentitySequence private model;

    function setUp() public {
        model = new IdentitySequence();
        handler = address(model);
    }

    function invariant_FixedCampaignKeepsOriginalPrincipal() external view {
        model.checkFixed();
    }

    function invariant_LiveClaimsFollowCurrentBinding() external view {
        model.checkLedger();
    }

    function invariant_PresentZeroRequiresActiveBinding() external view {
        model.checkPresence();
    }

    function invariant_LiveProofsFollowSourceAgeAndHead() external view {
        model.checkCurrent();
    }

    function testClaimAcrossRebindingAndCampaigns() external {
        model.step(2, 1, 0, 1); // B claims as A at the inclusive age limit
        model.step(2, 0, 0, 0); // A cannot claim again
        for (uint8 i = 1; i <= 4; ++i) {
            model.step(1, 1, 0, 0);
            model.checkPresence();
            model.checkCurrent();
            model.step(2, 1, 0, 0); // negative, removed, rebound with zero, merging
            model.checkLedger();
        }
        model.step(2, 2, 0, 1);
        model.step(3, 1, 0, 2); // the first snapshot survives
        model.checkFixed();
    }
}

/// Check the public two-day export using independent wallet amounts. The last
/// leaf has no sibling at the first level. Consolidation changes on day two.
contract TdhSequence is ConsumerStep {
    EligibilityVm private constant vm = EligibilityVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant NETWORK = bytes32(type(uint256).max / 255 * 7);

    struct Day {
        bytes32 root;
        bytes32 rule;
        bytes32 exportHash;
        uint64 height;
        uint64 sourceTime;
        bytes meta;
        bytes record;
    }

    IdentityCheckpoints private pins;
    Tdh private reader;
    Day[2] private daysByIndex;
    uint8 private head;
    uint8 private index;
    uint8 private sample;
    uint8 private variant;
    uint64 private maxAge = 60;

    constructor() {
        pins = new IdentityCheckpoints();
        reader = new Tdh(pins, NETWORK);
        string memory json = vm.readFile("fixtures/r19/standing/reference.json");
        for (uint256 i; i < 2; ++i) {
            Day storage d = daysByIndex[i];
            string memory n = vm.toString(i);
            string memory p = string.concat(".proofs[", n, "].");
            d.root = vm.parseJsonBytes32(json, string.concat(p, "blockRoot"));
            d.rule = vm.parseJsonBytes32(json, string.concat(".days[", n, "].tdhRuleId"));
            d.exportHash = vm.parseJsonBytes32(json, string.concat(".cycleRoots[", n, "]"));
            d.height = uint64(vm.parseJsonUint(json, string.concat(p, "height")));
            d.sourceTime = uint64(vm.parseJsonUint(json, string.concat(p, "nativeTime")) / 1000);
            d.meta = vm.parseJsonBytes(json, string.concat(p, "metaProof"));
            d.record = vm.parseJsonBytes(json, string.concat(p, "dayProof"));
        }
        _pin(0, 0);
    }

    function _pin(uint8 i, uint8 delay) private {
        head = i;
        Day storage d = daysByIndex[i];
        vm.warp(delay % 4 == 3 ? d.sourceTime - 1 : d.sourceTime + delay / 4);
        pins.accept(NETWORK, d.root, d.height, d.sourceTime);
    }

    function step(uint8 transition, uint8 subject, uint8 evidence, uint8 time) external {
        index = subject % 3;
        if (head == 0 && transition % 16 == 1) _pin(1, time);
        sample = evidence % (head + 1);
        variant = (evidence / 2) % 6;
        maxAge = transition % 8 == 2 ? 0 : uint64(subject) + 1;
        uint64 t = daysByIndex[head].sourceTime;
        uint64 requested = time % 4 == 0 ? t : time % 4 == 1 ? t + maxAge : time % 4 == 2 ? t + maxAge + 1 : t - 1;
        if (requested > block.timestamp) vm.warp(requested);
    }

    function _wallet(uint8 i) private pure returns (address) {
        return address(uint160(type(uint160).max / 15 * (i + 1)));
    }

    function _standing(uint8 day, uint8 i) private pure returns (Tdh.Standing memory) {
        bytes32 cid = bytes32(type(uint256).max / 255 * (i == 2 ? 0xc2 : 0xc1));
        return Tdh.Standing(cid, i == 2 ? 12 : day == 0 ? 91 : 125, i == 0 ? 60 : i == 1 ? 40 : 12, i == 2 ? 1 : 2);
    }

    function _leaf(uint8 i) private view returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.TdhWalletLeaf.v1"), _wallet(i), _standing(sample, i)));
    }

    function _inputs() private view returns (Tdh.Query memory q, Tdh.Proofs memory p) {
        Day storage d = daysByIndex[sample];
        q = Tdh.Query(d.root, d.height, sample + 1, d.rule, _wallet(index));
        p.meta = d.meta;
        p.day = d.record;
        p.standing = _standing(sample, index);
        p.index = index;
        p.siblings = new bytes32[](index == 2 ? 1 : 2);
        if (index == 2) {
            p.siblings[0] = List.node(_leaf(0), _leaf(1));
        } else {
            p.siblings[0] = _leaf(index ^ 1);
            p.siblings[1] = _leaf(2);
        }
    }

    function _check(Tdh.Query memory q, Tdh.Result memory r) private view {
        Day storage d = daysByIndex[sample];
        require(keccak256(abi.encode(r.query)) == keccak256(abi.encode(q)), "wallet query");
        require(
            r.sourceTime == d.sourceTime && r.boundary == uint64(sample + 1) * 1 days
                && r.tdhExportHash == d.exportHash,
            "cycle"
        );
        require(keccak256(abi.encode(r.standing)) == keccak256(abi.encode(_standing(sample, index))), "standing");
    }

    function checkPast() external view {
        (Tdh.Query memory q, Tdh.Proofs memory p) = _inputs();
        _check(q, reader.historical(q, p));
    }

    function checkCurrent() external view {
        (Tdh.Query memory q, Tdh.Proofs memory p) = _inputs();
        uint64 t = daysByIndex[head].sourceTime;
        bytes4 failure;
        if (sample != head) {
            failure = Tdh.WrongSnapshot.selector;
        } else if (maxAge == 0 || block.timestamp < t || block.timestamp > t + maxAge) {
            failure = Tdh.StaleSnapshot.selector;
        }
        try reader.current(q, p, maxAge) returns (Tdh.Result memory r) {
            require(failure == 0, "stale");
            _check(q, r);
        } catch (bytes memory reason) {
            require(failure != 0 && reason.length == 4 && bytes4(reason) == failure, "freshness refusal");
        }
    }

    function checkBinding() external view {
        (Tdh.Query memory q, Tdh.Proofs memory p) = _inputs();
        bytes4 failure;
        if (variant == 0) {
            q.wallet = _wallet((index + 1) % 3);
            failure = Tdh.WrongWallet.selector;
        } else if (variant == 1) {
            p.day = daysByIndex[1 - sample].record;
            failure = StateProof.WrongBlock.selector;
        } else if (variant == 2) {
            q.cycle = 2 - sample;
            failure = Tdh.WrongCycle.selector;
        } else if (variant == 3) {
            q.tdhRuleId = 0;
            failure = Tdh.WrongExport.selector;
        } else if (variant == 4) {
            p.standing = _standing(sample, (index + 1) % 3);
            failure = Tdh.WrongWallet.selector;
        } else {
            q.height = daysByIndex[1 - sample].height;
            failure = Tdh.WrongSnapshot.selector;
        }
        try reader.historical(q, p) {
            revert("misbound query");
        } catch (bytes memory reason) {
            require(reason.length == 4 && bytes4(reason) == failure, "binding refusal");
        }
    }
}

contract TdhConsumerTest is ConsumerTargets {
    TdhSequence private model;

    function setUp() public {
        model = new TdhSequence();
        handler = address(model);
    }

    function invariant_HistoricalWalletTracksExactCycle() external view {
        model.checkPast();
    }

    function invariant_CurrentWalletRequiresFreshAppliedDay() external view {
        model.checkCurrent();
    }

    function invariant_WalletWitnessCannotCrossDaysOrAccounts() external view {
        model.checkBinding();
    }

    function testEveryWalletAcrossTheDayChange() external {
        for (uint8 day; day < 2; ++day) {
            for (uint8 i; i < 6; ++i) {
                model.step(day, i, i * 2 + day, i);
                model.checkPast();
                model.checkCurrent();
                model.checkBinding();
            }
        }
        model.step(0, 2, 0, 1);
        model.checkPast();
        model.checkCurrent();
    }
}
