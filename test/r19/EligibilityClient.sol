// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Eligibility} from "../../src/r19/Eligibility.sol";
import {IdentityReader} from "../../src/r19/IdentityReader.sol";
import {IdentityCheckpoints} from "./IdentityCheckpoints.sol";

interface EligibilityVm {
    function readFile(string calldata path) external view returns (string memory);
    function parseJsonBytes32(string calldata json, string calldata key) external pure returns (bytes32);
    function parseJsonBytes(string calldata json, string calldata key) external pure returns (bytes memory);
    function parseJsonUint(string calldata json, string calldata key) external pure returns (uint256);
    function parseJsonBool(string calldata json, string calldata key) external pure returns (bool);
    function toString(uint256) external pure returns (string memory);
    function toString(int256) external pure returns (string memory);
    function toString(bytes32) external pure returns (string memory);
    function prank(address) external;
    function warp(uint256) external;
    function expectRevert(bytes4) external;
}

/// Offline Foundry client. All checkpoint choices and wallet impersonation stay in the local EVM.
contract EligibilityClient {
    EligibilityVm internal constant vm = EligibilityVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 internal constant PRINCIPAL_A = bytes32(type(uint256).max / 255 * 0xaa);
    bytes32 internal constant PRINCIPAL_B = bytes32(type(uint256).max / 255 * 0xbb);
    bytes32 internal constant CATEGORY = bytes32(type(uint256).max / 255 * 0xcc);
    bytes32 internal constant ALL = bytes32(type(uint256).max);
    uint64 internal constant AGE = 60;

    struct Point {
        string path;
        bytes32 network;
        bytes32 root;
        uint64 height;
        uint64 time;
    }

    IdentityCheckpoints internal checkpoints;
    IdentityReader internal reader;

    /// Compare a fixed initial snapshot to a named latest fixture under the same threshold.
    function run(string calldata latest, string calldata wallet, string calldata rating, int128 minimum)
        external
        returns (string memory historical, string memory current)
    {
        string memory json = vectors();
        Point memory initial = start(json);
        Point memory head = initial;
        if (!same(latest, "initial")) {
            require(same(latest, "changed") || same(latest, "removed") || same(latest, "rebound"), "unknown step");
            head = advance(json, latest);
        }
        bytes32 category;
        if (same(rating, "rep")) category = ALL;
        else if (same(rating, "category")) category = CATEGORY;
        else require(same(rating, "nic"), "unknown rating");
        address caller = account(wallet);
        Eligibility past = campaign("snapshot", category, minimum, initial.root);
        Eligibility nowApp = campaign("current", category, minimum, 0);
        historical = simulate(past, caller, initial, proofs(json, initial, wallet, rating));
        current = simulate(nowApp, caller, head, proofs(json, head, wallet, rating));
    }

    function simulate(Eligibility app, address wallet, Point memory p, IdentityReader.Proofs memory input)
        internal
        returns (string memory)
    {
        (IdentityReader.Result memory r, bool qualifies) = app.preview(wallet, p.root, p.height, input);
        if (qualifies) {
            vm.prank(wallet);
            app.claim(p.root, p.height, input);
            require(app.claimedBy(r.principal) == wallet);
        }
        string memory asOf = string.concat(
            "height ",
            vm.toString(uint256(r.height)),
            ", root ",
            vm.toString(r.blockRoot),
            ", Unix time ",
            vm.toString(uint256(r.sourceTime)),
            ", rule ",
            vm.toString(uint256(r.ruleVersion))
        );
        if (!r.bound) return string.concat(asOf, ", unbound, denied");
        return string.concat(
            asOf,
            ", principal ",
            vm.toString(r.principal),
            ", status ",
            vm.toString(uint256(r.status)),
            ", binding cycle ",
            vm.toString(uint256(r.boundCycle)),
            ", total ",
            r.present ? vm.toString(int256(r.total)) : "absent",
            qualifies ? ", claimed" : ", denied"
        );
    }

    function vectors() internal view returns (string memory) {
        return vm.readFile("fixtures/r19/identity/vectors.json");
    }

    function start(string memory json) internal returns (Point memory initial) {
        checkpoints = new IdentityCheckpoints();
        initial = advance(json, "initial");
        reader = new IdentityReader(checkpoints, initial.network);
    }

    function advance(string memory json, string memory name) internal returns (Point memory p) {
        p = point(json, name);
        vm.warp(p.time);
        checkpoints.accept(p.network, p.root, p.height, p.time);
    }

    function point(string memory json, string memory name) internal pure returns (Point memory p) {
        p.path = string.concat(".", name, ".");
        p.network = vm.parseJsonBytes32(json, string.concat(p.path, "networkId"));
        p.root = vm.parseJsonBytes32(json, string.concat(p.path, "blockRoot"));
        p.height = uint64(vm.parseJsonUint(json, string.concat(p.path, "height")));
        p.time = uint64(vm.parseJsonUint(json, string.concat(p.path, "nativeTime")) / 1000);
    }

    function campaign(bytes32 action, bytes32 category, int128 minimum, bytes32 snapshot)
        internal
        returns (Eligibility)
    {
        return new Eligibility(
            reader, action, category == 0 ? 2 : 1, category, minimum, snapshot, snapshot == 0 ? AGE : 0
        );
    }

    function same(string memory a, string memory b) internal pure returns (bool) {
        return keccak256(bytes(a)) == keccak256(bytes(b));
    }

    function account(string memory wallet) internal pure returns (address) {
        if (same(wallet, "A")) return 0x1111111111111111111111111111111111111111;
        if (same(wallet, "B")) return 0x2222222222222222222222222222222222222222;
        if (same(wallet, "C")) return 0x3333333333333333333333333333333333333333;
        require(same(wallet, "D"), "unknown wallet");
        return 0x4444444444444444444444444444444444444444;
    }

    // The JSON answer selects candidate witnesses only. The reader verifies all three against one root.
    function proofs(string memory json, Point memory p, string memory wallet, string memory rating)
        internal
        pure
        returns (IdentityReader.Proofs memory input)
    {
        string memory binding = string.concat(p.path, "binding", wallet);
        input.binding = vm.parseJsonBytes(json, string.concat(binding, ".stateProof"));
        if (!vm.parseJsonBool(json, string.concat(binding, ".member"))) return input;
        bytes32 id = vm.parseJsonBytes32(json, string.concat(binding, ".answer.principalId"));
        require(id == PRINCIPAL_A || id == PRINCIPAL_B, "unknown principal");
        string memory suffix = id == PRINCIPAL_A ? "A" : "B";
        input.principal = vm.parseJsonBytes(json, string.concat(p.path, "principal", suffix, ".stateProof"));
        input.rating = vm.parseJsonBytes(json, string.concat(p.path, rating, suffix, ".stateProof"));
    }
}
