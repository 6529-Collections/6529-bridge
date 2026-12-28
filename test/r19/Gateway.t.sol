// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "../../src/r19/ICheckpoints.sol";
import {Outbox} from "../../src/r19/Outbox.sol";
import {ConsumptionRegister} from "../../src/r19/ConsumptionRegister.sol";
import {BridgeAdmissions} from "../../src/r19/BridgeAdmissions.sol";
import {Gateway, GatewayToken} from "../../src/r19/Gateway.sol";

interface GatewayVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }
    function readFile(string calldata path) external view returns (string memory);
    function parseJsonBytes32(string calldata json, string calldata key) external pure returns (bytes32);
    function parseJsonBytes(string calldata json, string calldata key) external pure returns (bytes memory);
    function parseJsonUint(string calldata json, string calldata key) external pure returns (uint256);
    function parseJsonAddress(string calldata json, string calldata key) external pure returns (address);
    function etch(address target, bytes calldata code) external;
    function setNonce(address target, uint64 nonce) external;
    function roll(uint256 height) external;
    function warp(uint256 time) external;
    function prank(address caller) external;
    function prank(address caller, address origin) external;
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function expectRevert() external;
    function expectRevert(bytes4 selector) external;
}

/// Fixed test roots for the validator-generated admission and lock.
abstract contract GatewaySetup is ICheckpoints {
    GatewayVm internal constant vm = GatewayVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    Gateway internal constant gateway = Gateway(0x0303030303030303030303030303030303030303);
    ConsumptionRegister internal constant register = ConsumptionRegister(0x0101010101010101010101010101010101010101);
    address internal constant recipient = 0x1111111111111111111111111111111111111111;
    address internal constant burner = 0x2222222222222222222222222222222222222222;
    address internal constant relayer = 0x3333333333333333333333333333333333333333;
    string internal fixture;
    bytes32 internal network;
    bytes32 internal admission;
    bytes32 internal locked;
    bytes32 internal outboxRoot;
    bytes internal backing;
    Outbox.Entry internal entry;
    Outbox.Proof internal path;

    function checkpoint(bytes32 root) external view returns (bytes32, bytes32, uint64, uint64, uint64) {
        if (root == admission) return (network, bytes32(0), 99, 1800000000, 1800000000);
        require(root == locked);
        if (entry.index == 1) return (network, outboxRoot, 101, 1800000024, 1800000036);
        return (network, outboxRoot, 100, 1800000000, 1800000012);
    }

    function latest(bytes32 id) external view returns (bytes32) {
        require(id == network);
        return locked;
    }

    function _hash(string memory key) internal view returns (bytes32) {
        return vm.parseJsonBytes32(fixture, key);
    }

    function _bytes(string memory key) internal view returns (bytes memory) {
        return vm.parseJsonBytes(fixture, key);
    }

    function setUp() public {
        fixture = vm.readFile("fixtures/r19/gateway/gateway.json");
        network = _hash(".network");
        admission = _hash(".admission");
        locked = _hash(".mint.blockRoot");
        outboxRoot = _hash(".mint.outboxRoot");
        backing = _bytes(".mint.proof");
        entry = Outbox.Entry(
            0,
            3,
            _hash(".line"),
            _hash(".mint.policy"),
            address(gateway),
            0,
            3,
            _hash(".mint.dataHash"),
            uint64(vm.parseJsonUint(fixture, ".mint.notBefore")),
            0,
            uint64(vm.parseJsonUint(fixture, ".mint.expiresAt")),
            _hash(".mint.origin"),
            address(register)
        );
        path.blockRoot = locked;
        path.count = 1;
        BridgeAdmissions admissions = new BridgeAdmissions(this, network);
        vm.etch(address(register), address(new ConsumptionRegister(this, network, admissions)).code);
        vm.etch(address(gateway), address(new Gateway(register, entry.issuer, 1000)).code);
        vm.setNonce(address(gateway), 1);
        vm.roll(100);
        vm.warp(1800000000);
    }

    function _activate() internal returns (GatewayToken) {
        gateway.activate(
            BridgeAdmissions.Proof(
                admission,
                3,
                _bytes(".contractProof"),
                _bytes(".admissionProof"),
                _bytes(".ethLineProof"),
                _bytes(".registerProof")
            )
        );
        return gateway.token();
    }

    function _execute() internal {
        vm.roll(101);
        vm.warp(1800000012);
        vm.prank(relayer);
        gateway.execute(entry, path, backing, 1, recipient, 100);
    }

    function _transfer() internal {
        GatewayToken token = gateway.token();
        vm.prank(recipient);
        require(token.transfer(burner, 40));
    }

    function _return() internal {
        vm.roll(102);
        vm.warp(1800000024);
        vm.prank(burner, burner);
        gateway.burnToReturn(15);
    }
}

contract GatewayTest is GatewaySetup {
    function _checkBurn(bytes memory expected) private {
        GatewayVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 2 && logs[1].emitter == address(gateway));
        require(logs[1].topics.length == 2 && logs[1].topics[0] == _hash(".logs.burnedTopic"));
        require(logs[1].topics[1] == bytes32(uint256(1)) && keccak256(logs[1].data) == keccak256(expected));
    }

    function testRoundTrip() public {
        vm.recordLogs();
        GatewayToken token = _activate();
        GatewayVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 3);
        for (uint256 i = 1; i <= 2; i++) {
            require(logs[i].emitter == address(gateway) && logs[i].topics.length == 2);
            require(logs[i].topics[0] == _hash(".logs.limitTopic") && uint256(logs[i].topics[1]) == (i == 1 ? 3 : 5));
            require(abi.decode(logs[i].data, (uint128)) == (i == 1 ? 1000 : 1));
        }
        require(address(token) == vm.parseJsonAddress(fixture, ".token"));
        require(token.vault() == address(gateway) && token.decimals() == 18 && token.totalSupply() == 0);
        vm.recordLogs();
        _execute();
        logs = vm.getRecordedLogs();
        require(logs.length == 2 && logs[0].emitter == address(register));
        require(logs[0].topics.length == 1 && logs[0].topics[0] == _hash(".logs.consumedTopic"));
        require(keccak256(logs[0].data) == keccak256(_bytes(".logs.consumed")));
        require(token.balanceOf(recipient) == 100 && token.totalSupply() == 100);
        _transfer();
        require(token.balanceOf(recipient) == 60 && token.balanceOf(burner) == 40 && token.totalSupply() == 100);
        vm.recordLogs();
        _return();
        _checkBurn(_bytes(".logs.return"));
        require(token.balanceOf(recipient) == 60 && token.balanceOf(burner) == 25 && token.totalSupply() == 85);
        require(gateway.totalMinted() == 100 && gateway.sequence() == 1);
    }

    function testDestroyAndBurnPace() public {
        GatewayToken token = _activate();
        _execute();
        _transfer();
        vm.roll(102);
        vm.recordLogs();
        vm.prank(burner);
        gateway.destroy(15);
        _checkBurn(_bytes(".logs.destroy"));
        require(token.totalSupply() == 85 && token.balanceOf(burner) == 25);
        vm.roll(105);
        vm.prank(burner, burner);
        vm.expectRevert(Gateway.TooSoon.selector);
        gateway.burnToReturn(1);
        vm.roll(106);
        vm.prank(burner, burner);
        gateway.burnToReturn(1);
        require(gateway.sequence() == 2 && token.totalSupply() == 84 && token.balanceOf(burner) == 24);
    }

    function testOnlyGatewayCanMintOrBurnAndOnlyForTheCaller() public {
        GatewayToken token = _activate();
        vm.expectRevert();
        token.mint(recipient, 0, 100);
        _execute();
        vm.expectRevert();
        token.burn(recipient, 0, 1);
        vm.prank(burner, burner);
        vm.expectRevert();
        gateway.burnToReturn(1);
        vm.prank(recipient, burner);
        vm.expectRevert(Gateway.InvalidSender.selector);
        gateway.burnToReturn(1);
        vm.prank(recipient, recipient);
        vm.expectRevert(Gateway.BelowMinimum.selector);
        gateway.burnToReturn(0);
        require(gateway.sequence() == 0 && token.totalSupply() == 100);
        vm.prank(recipient, recipient);
        gateway.burnToReturn(100);
        require(gateway.sequence() == 1 && token.totalSupply() == 0);
    }

    function testAdmissionAndMixedRootRollback() public {
        vm.expectRevert(Gateway.InvalidLine.selector);
        gateway.execute(entry, path, backing, 1, recipient, 100);
        vm.roll(99);
        vm.expectRevert(BridgeAdmissions.InvalidAdmission.selector);
        _activate();
        vm.roll(100);
        GatewayToken token = _activate();
        vm.warp(1800000012);
        bytes memory old = _bytes(".admissionProof");
        vm.expectRevert();
        gateway.execute(entry, path, old, 1, recipient, 100);
        require(!register.consumed(address(gateway), 0) && token.totalSupply() == 0);
        _execute();
        require(register.consumed(address(gateway), 0) && token.totalSupply() == 100);
    }

    function testDelayedMintEitherRelayerAndExclusiveExpiry() public {
        GatewayToken token = _activate();
        vm.warp(entry.expiresAt - 1);
        vm.prank(relayer);
        vm.expectRevert(ConsumptionRegister.InvalidEntry.selector);
        gateway.execute(entry, path, backing, 1, burner, 100);
        vm.prank(burner);
        gateway.execute(entry, path, backing, 1, recipient, 100);
        vm.roll(110);
        vm.prank(relayer);
        vm.expectRevert(ConsumptionRegister.AlreadyConsumed.selector);
        gateway.execute(entry, path, backing, 1, recipient, 100);
        require(token.totalSupply() == 100 && token.balanceOf(recipient) == 100);
    }

    function testExpiredMintNeverConsumes() public {
        GatewayToken token = _activate();
        vm.warp(entry.expiresAt);
        vm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        gateway.execute(entry, path, backing, 1, recipient, 100);
        require(!register.consumed(address(gateway), 0) && token.totalSupply() == 0);
    }

    function testCumulativeBackingIncludesRefunds() public {
        GatewayToken token = _activate();
        // Explicit negative fixture. Its leaf matches, but out minus refunds is only 99.
        locked = _hash(".invalid.blockRoot");
        path.blockRoot = locked;
        backing = _bytes(".invalid.proof");
        vm.warp(1800000012);
        vm.expectRevert(Gateway.Unbacked.selector);
        gateway.execute(entry, path, backing, 1, recipient, 100);
        require(!register.consumed(address(gateway), 0) && token.totalSupply() == 0);
        require(gateway.totalMinted() == 0 && register.nextBlock() == 0);
    }

    function testCapAndFractionalRefill() public {
        GatewayToken token = _activate();
        // Fork at admission. Mint to the exact cap, then return one base unit.
        locked = _hash(".full.blockRoot");
        path.blockRoot = locked;
        entry.dataHash = _hash(".full.dataHash");
        outboxRoot = _hash(".full.outboxRoot");
        vm.warp(1800000012);
        gateway.execute(entry, path, _bytes(".full.proof"), 1, recipient, 1000);
        require(token.totalSupply() == gateway.cap());
        address locker = address(0xa1);
        vm.prank(recipient);
        require(token.transfer(locker, 1));
        vm.prank(locker, locker);
        gateway.burnToReturn(1);
        require(token.totalSupply() == 999);

        // The source relocks that unit. Outstanding supply has room immediately,
        // but 1,000 units per day require 86.4 seconds of refill.
        locked = _hash(".refill.blockRoot");
        path.blockRoot = locked;
        path.count = 2;
        path.siblings.push(_hash(".full.id"));
        outboxRoot = _hash(".refill.outboxRoot");
        entry.index = 1;
        entry.notBefore += 24;
        entry.expiresAt += 24;
        entry.origin = _hash(".refill.origin");
        entry.dataHash = _hash(".refill.dataHash");
        backing = _bytes(".refill.proof");
        vm.roll(108);
        vm.warp(1800000012 + 86);
        vm.expectRevert(Gateway.CapExceeded.selector);
        gateway.execute(entry, path, backing, 2, recipient, 1);
        require(!register.consumed(address(gateway), 1) && token.totalSupply() == 999);
        vm.warp(1800000012 + 87);
        gateway.execute(entry, path, backing, 2, recipient, 1);
        require(register.consumed(address(gateway), 1) && token.totalSupply() == 1000);
        require(gateway.totalMinted() == 1001);
    }
}
