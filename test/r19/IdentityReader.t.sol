// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IdentityReader} from "../../src/r19/IdentityReader.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {IdentityCheckpoints} from "./IdentityCheckpoints.sol";

interface IdentityReaderVm {
    function readFile(string calldata) external view returns (string memory);
    function parseJsonBytes(string calldata, string calldata) external pure returns (bytes memory);
    function parseJsonBytes32(string calldata, string calldata) external pure returns (bytes32);
    function parseJsonUint(string calldata, string calldata) external pure returns (uint256);
    function parseJsonInt(string calldata, string calldata) external pure returns (int256);
    function parseJsonBool(string calldata, string calldata) external pure returns (bool);
    function expectRevert() external;
    function expectRevert(bytes4) external;
    function warp(uint256) external;
}

/// Every accepted root here is supplied by a test. The validator fixture
/// answers, including signed values and counts, are read independently of proofs.
contract IdentityReaderTest {
    IdentityReaderVm constant vm = IdentityReaderVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    address constant A = 0x1111111111111111111111111111111111111111;
    address constant B = 0x2222222222222222222222222222222222222222;
    address constant C = 0x3333333333333333333333333333333333333333;
    address constant D = 0x4444444444444444444444444444444444444444;
    bytes32 constant ALL = bytes32(type(uint256).max);
    bytes32 constant CATEGORY = 0xcccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc;

    struct Snapshot {
        bytes32 root;
        uint64 height;
        uint64 time;
    }

    IdentityCheckpoints pins;
    IdentityReader reader;
    bytes32 network;

    function _json() internal view returns (string memory) {
        return vm.readFile("fixtures/r19/identity/vectors.json");
    }

    function setUp() public {
        pins = new IdentityCheckpoints();
        network = vm.parseJsonBytes32(_json(), ".initial.networkId");
        reader = new IdentityReader(pins, network);
    }

    function _snapshot(string memory json, string memory name) internal pure returns (Snapshot memory s) {
        s.root = vm.parseJsonBytes32(json, string.concat(name, ".blockRoot"));
        s.height = uint64(vm.parseJsonUint(json, string.concat(name, ".height")));
        s.time = uint64(vm.parseJsonUint(json, string.concat(name, ".nativeTime")) / 1000);
    }

    function _accept(string memory json, string memory name) internal returns (Snapshot memory s) {
        s = _snapshot(json, name);
        pins.accept(network, s.root, s.height, s.time);
    }

    function _proof(string memory json, string memory name, string memory field) internal pure returns (bytes memory) {
        return vm.parseJsonBytes(json, string.concat(name, field, ".stateProof"));
    }

    function _proofs(
        string memory json,
        string memory name,
        string memory binding,
        string memory principal,
        string memory rating
    ) internal pure returns (IdentityReader.Proofs memory p) {
        p.binding = _proof(json, name, binding);
        if (bytes(principal).length != 0) {
            p.principal = _proof(json, name, principal);
            p.rating = _proof(json, name, rating);
        }
    }

    function _nic(string memory json, string memory name) internal pure returns (IdentityReader.Proofs memory) {
        return _proofs(json, name, ".bindingA", ".principalA", ".nicA");
    }

    function _check(
        string memory json,
        string memory name,
        address wallet,
        string memory binding,
        string memory principal,
        string memory rating,
        uint8 matter,
        bytes32 category
    ) internal view returns (IdentityReader.Result memory r) {
        Snapshot memory s = _snapshot(json, name);
        IdentityReader.Proofs memory p = _proofs(json, name, binding, principal, rating);
        r = reader.historical(s.root, s.height, wallet, matter, category, p);
        require(r.blockRoot == s.root && r.height == s.height && r.sourceTime == s.time);
        require(r.ruleVersion == vm.parseJsonUint(json, string.concat(name, ".ruleVersion")));
        require(r.bound == vm.parseJsonBool(json, string.concat(name, binding, ".member")));
        if (!r.bound) {
            require(!r.present && r.principal == 0 && r.status == 0);
            return r;
        }
        require(r.principal == vm.parseJsonBytes32(json, string.concat(name, binding, ".answer.principalId")));
        require(r.boundCycle == vm.parseJsonUint(json, string.concat(name, binding, ".answer.boundCycle")));
        require(r.status == vm.parseJsonUint(json, string.concat(name, principal, ".answer.status")));
        require(r.kind == vm.parseJsonUint(json, string.concat(name, principal, ".answer.kind")));
        require(r.present == vm.parseJsonBool(json, string.concat(name, rating, ".member")));
        if (r.present) {
            require(r.total == vm.parseJsonInt(json, string.concat(name, rating, ".answer.sum")));
            require(r.count == vm.parseJsonUint(json, string.concat(name, rating, ".answer.raters")));
        }
    }

    function testRustAnswersAcrossRatingChangeRemovalAndRebinding() external {
        string memory json = _json();
        string[5] memory names = [".initial", ".changed", ".removed", ".rebound", ".limits"];
        for (uint256 i; i < names.length; ++i) {
            string memory name = names[i];
            _accept(json, name);
            IdentityReader.Result memory a = _check(json, name, A, ".bindingA", ".principalA", ".nicA", 2, 0);
            IdentityReader.Result memory rep = _check(json, name, A, ".bindingA", ".principalA", ".repA", 1, ALL);
            IdentityReader.Result memory cat =
                _check(json, name, A, ".bindingA", ".principalA", ".categoryA", 1, CATEGORY);
            require(cat.count == 1 && cat.total == 125);
            IdentityReader.Result memory c = _check(json, name, C, ".bindingC", ".principalB", ".nicB", 2, 0);
            require(c.present && c.total == 0);
            require(!_check(json, name, C, ".bindingC", ".principalB", ".repB", 1, ALL).present);
            require(!_check(json, name, C, ".bindingC", ".principalB", ".categoryB", 1, CATEGORY).present);
            require(!_check(json, name, D, ".bindingD", "", "", 2, 0).bound);
            if (i < 2) {
                require(_check(json, name, B, ".bindingB", ".principalA", ".nicA", 2, 0).principal == a.principal);
            } else if (i == 2) {
                require(!_check(json, name, B, ".bindingB", "", "", 2, 0).bound);
            } else {
                require(_check(json, name, B, ".bindingB", ".principalB", ".nicB", 2, 0).principal == c.principal);
            }
            if (i == 4) {
                require(c.status == 3 && a.status == 1);
                require(a.total == type(int128).max && a.count == type(uint64).max);
                require(rep.total == type(int128).min && rep.count == type(uint64).max);
            } else {
                require(rep.total == 200 && rep.count == 2);
                require(i == 0 ? a.total > 0 : a.total < 0);
            }
        }
    }

    function testCurrentRequiresLatestAndExplicitSourceAge() external {
        string memory json = _json();
        Snapshot memory s = _accept(json, ".initial");
        IdentityReader.Proofs memory p = _nic(json, ".initial");
        vm.warp(s.time - 1);
        vm.expectRevert(IdentityReader.StaleSnapshot.selector);
        reader.current(s.root, s.height, A, 2, 0, p, 60);
        vm.warp(s.time);
        vm.expectRevert(IdentityReader.StaleSnapshot.selector);
        reader.current(s.root, s.height, A, 2, 0, p, 0);
        vm.warp(s.time + 60);
        require(reader.current(s.root, s.height, A, 2, 0, p, 60).total == 100);
        vm.warp(s.time + 61);
        vm.expectRevert(IdentityReader.StaleSnapshot.selector);
        reader.current(s.root, s.height, A, 2, 0, p, 60);
        Snapshot memory newer = _accept(json, ".changed");
        vm.warp(newer.time);
        vm.expectRevert(IdentityReader.WrongSnapshot.selector);
        reader.current(s.root, s.height, A, 2, 0, p, type(uint64).max);
        require(reader.historical(s.root, s.height, A, 2, 0, p).total == 100);
        require(reader.current(newer.root, newer.height, A, 2, 0, _nic(json, ".changed"), 60).total == -1);
    }

    function testLateAcceptanceCannotRefreshAnOldSourceBlock() external {
        string memory json = _json();
        Snapshot memory s = _snapshot(json, ".initial");
        IdentityReader.Proofs memory p = _nic(json, ".initial");
        vm.warp(s.time + 61);
        pins.accept(network, s.root, s.height, s.time);
        vm.expectRevert(IdentityReader.StaleSnapshot.selector);
        reader.current(s.root, s.height, A, 2, 0, p, 60);
        require(reader.historical(s.root, s.height, A, 2, 0, p).total == 100);
    }

    function testUnknownWrongNetworkHeightOrSourceTime() external {
        string memory json = _json();
        Snapshot memory s = _snapshot(json, ".initial");
        IdentityReader.Proofs memory p = _nic(json, ".initial");
        vm.expectRevert();
        reader.historical(s.root, s.height, A, 2, 0, p);
        pins.accept(network, s.root, s.height, s.time + 1);
        vm.expectRevert(IdentityReader.WrongSnapshot.selector);
        reader.historical(s.root, s.height, A, 2, 0, p);
        vm.expectRevert(IdentityReader.WrongSnapshot.selector);
        reader.historical(s.root, s.height + 1, A, 2, 0, p);
        bytes32 wrong = ~network;
        IdentityCheckpoints other = new IdentityCheckpoints();
        other.accept(wrong, s.root, s.height, s.time);
        IdentityReader mislabelled = new IdentityReader(other, wrong);
        vm.expectRevert(IdentityReader.WrongSnapshot.selector);
        mislabelled.historical(s.root, s.height, A, 2, 0, p);
    }

    function testMissingHeaderAndUnacceptedHeadAreNotCurrent() external {
        string memory json = _json();
        Snapshot memory s = _accept(json, ".initial");
        IdentityReader.Proofs memory p = _nic(json, ".initial");
        vm.warp(s.time);
        p.rating = vm.parseJsonBytes(json, ".failures.missingHeader.treeProof");
        vm.expectRevert(StateProof.InvalidProof.selector);
        reader.current(s.root, s.height, A, 2, 0, p, 60);
        p.rating = vm.parseJsonBytes(json, ".failures.headOnly.stateProof");
        vm.expectRevert(StateProof.WrongBlock.selector);
        reader.current(s.root, s.height, A, 2, 0, p, 60);

        Snapshot memory head = _snapshot(json, ".changed");
        p = _nic(json, ".changed");
        vm.warp(head.time);
        vm.expectRevert(IdentityReader.WrongSnapshot.selector);
        reader.current(head.root, head.height, A, 2, 0, p, 60);
    }

    function testWrongScopeMixedHeightOrMissingEvidence() external {
        string memory json = _json();
        Snapshot memory s = _accept(json, ".initial");
        IdentityReader.Proofs memory p = _nic(json, ".initial");
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.historical(s.root, s.height, B, 2, 0, p);
        vm.expectRevert(IdentityReader.InvalidScope.selector);
        reader.historical(s.root, s.height, A, 2, ALL, p);
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.historical(s.root, s.height, A, 1, ALL, p);
        p.rating = _proof(json, ".initial", ".categoryA");
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.historical(s.root, s.height, A, 1, ALL, p);
        p.principal = _proof(json, ".initial", ".principalB");
        p.rating = _proof(json, ".initial", ".nicB");
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.historical(s.root, s.height, A, 2, 0, p);
        p.principal = _proof(json, ".initial", ".principalA");
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.historical(s.root, s.height, A, 2, 0, p);
        p.rating = _proof(json, ".changed", ".nicA");
        vm.expectRevert(StateProof.WrongBlock.selector);
        reader.historical(s.root, s.height, A, 2, 0, p);
        p.rating = "";
        vm.expectRevert(StateProof.InvalidProof.selector);
        reader.historical(s.root, s.height, A, 2, 0, p);
        p.principal = "";
        vm.expectRevert(StateProof.InvalidProof.selector);
        reader.historical(s.root, s.height, A, 2, 0, p);
        p.binding = _proof(json, ".initial", ".bindingD");
        p.rating = _proof(json, ".initial", ".nicA");
        vm.expectRevert(IdentityReader.InvalidRecord.selector);
        reader.historical(s.root, s.height, D, 2, 0, p);
    }
}
