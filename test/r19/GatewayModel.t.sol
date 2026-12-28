// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {GatewaySetup, GatewayVm} from "./Gateway.t.sol";
import {Gateway, GatewayToken} from "../../src/r19/Gateway.sol";
import {ConsumptionRegister} from "../../src/r19/ConsumptionRegister.sol";
import {Outbox} from "../../src/r19/Outbox.sol";

/// GatewaySetup supplies synthetic finalized checkpoints. The real admission,
/// register, gateway and token execute the two locks from gateway.json. A burn
/// counts as an emitted instruction only. No source settlement is simulated.
contract GatewayBook is GatewaySetup {
    struct Lock {
        bytes32 root;
        bytes32 outbox;
        bytes32 payload;
        bytes proof;
    }

    GatewayToken private asset;
    Lock private full;
    Lock private refill;
    Lock private shortfall;
    bytes32 private sibling;
    bytes32 private secondOrigin;
    bytes32 private burnedTopic;
    uint256[3] private units;
    uint256[3][3] private limits;
    uint256 private returned;
    uint256 private destroyed;
    uint256 private firstAt;
    uint256 private lastMintBlock;
    uint256 private lastBurnBlock;
    uint256 private burns;
    bool private refilled;

    function open() external {
        asset = _activate();
        full = Lock(_hash(".full.blockRoot"), _hash(".full.outboxRoot"), _hash(".full.dataHash"), _bytes(".full.proof"));
        refill = Lock(
            _hash(".refill.blockRoot"), _hash(".refill.outboxRoot"), _hash(".refill.dataHash"), _bytes(".refill.proof")
        );
        // Same index as the first lock, but its 100-unit claim has only 99 units net of refunds.
        shortfall = Lock(_hash(".invalid.blockRoot"), outboxRoot, entry.dataHash, _bytes(".invalid.proof"));
        sibling = _hash(".full.id");
        secondOrigin = _hash(".refill.origin");
        burnedTopic = _hash(".logs.burnedTopic");
    }

    function _actor(uint256 slot) private pure returns (address) {
        return slot == 0 ? recipient : slot == 1 ? burner : relayer;
    }

    function advance(uint16 secondsSeed, uint8 blocksSeed) external {
        vm.roll(block.number + blocksSeed % 6);
        uint256 next = block.timestamp + secondsSeed % 176;
        if (secondsSeed >= 65534) {
            uint256 edge = entry.expiresAt + (firstAt == 0 ? 0 : 24);
            next = edge - (65535 - secondsSeed);
        }
        if (next > block.timestamp) vm.warp(next);
    }

    function _attempt(
        Outbox.Entry memory e,
        Outbox.Proof memory p,
        Lock storage item,
        uint128 amount,
        bool other,
        uint8 mode
    ) private {
        // Switch the synthetic checkpoint reader to the chosen archived proof.
        locked = item.root;
        outboxRoot = item.outbox;
        entry.index = e.index;
        p.blockRoot = locked;
        e.dataHash = item.payload;
        if (mode == 1) e.register = address(asset);
        if (mode == 2) e.line = address(asset);
        if (mode == 3) e.issuer = bytes32(uint256(1));
        bytes4 refusal;
        if (mode == 1) {
            refusal = ConsumptionRegister.WrongRegister.selector;
        } else if (mode == 2) {
            refusal = ConsumptionRegister.InvalidEntry.selector;
        } else if (mode == 3) {
            refusal = Gateway.InvalidMint.selector;
        } else if (e.index == 0 ? firstAt != 0 : refilled) {
            refusal = ConsumptionRegister.AlreadyConsumed.selector;
        } else if (block.timestamp < 1800000012 + e.index * 24 || block.timestamp >= e.expiresAt) {
            refusal = ConsumptionRegister.InvalidTime.selector;
        } else if (lastMintBlock != 0 && block.number - lastMintBlock < 2) {
            refusal = ConsumptionRegister.TooSoon.selector;
        } else if (mode == 4) {
            refusal = Gateway.Unbacked.selector;
        }
        // The first lock empties the daily budget. Replacing one unit needs
        // ceil(86400 / 1000) seconds AND a previously burned unit.
        else if (e.index == 1 && (returned + destroyed == 0 || block.timestamp - firstAt < 87)) {
            refusal = Gateway.CapExceeded.selector;
        }

        bytes memory payload = abi.encodeCall(Gateway.execute, (e, p, item.proof, e.index + 1, recipient, amount));
        vm.prank(other ? burner : relayer);
        (bool ok, bytes memory data) = address(gateway).call(payload);
        if (refusal != 0) {
            require(!ok && data.length == 4 && bytes4(data) == refusal, "mint refusal");
            return;
        }
        require(ok, "valid mint refused");
        if (e.index == 0) firstAt = block.timestamp;
        else refilled = true;
        lastMintBlock = block.number;
        units[0] += amount;
    }

    function relay(bool second, bool other, uint8 seed) external {
        Outbox.Entry memory e = entry;
        Outbox.Proof memory p = path;
        uint8 mode = seed % 10;
        // Only expose the relock after the first lock, in source order.
        if (second && firstAt != 0 && mode != 4) {
            e.index = 1;
            e.notBefore += 24;
            e.expiresAt += 24;
            e.origin = secondOrigin;
            p.count = 2;
            p.siblings = new bytes32[](1);
            p.siblings[0] = sibling;
            _attempt(e, p, refill, 1, other, mode);
        } else {
            e.index = 0;
            if (mode == 4) _attempt(e, p, shortfall, 100, other, mode);
            else _attempt(e, p, full, 1000, other, mode);
        }
    }

    function approve(uint8 holder, uint8 caller, uint16 seed) external {
        uint256 amount = seed == 65535 ? type(uint256).max : seed % 1002;
        vm.prank(_actor(holder % 3));
        require(asset.approve(_actor(caller % 3), amount));
        limits[holder % 3][caller % 3] = amount;
    }

    function move(uint8 holder, uint8 caller, uint8 receiver, uint16 seed, bool delegated) external {
        uint8 i = holder % 3;
        uint8 j = caller % 3;
        uint8 k = receiver % 3;
        uint256 amount = seed % 1002;
        address to = receiver == 255 ? address(gateway) : _actor(k);
        bool allowed = receiver != 255 && amount <= units[i] && (!delegated || amount <= limits[i][j]);
        bytes memory payload = delegated
            ? abi.encodeCall(asset.transferFrom, (_actor(i), to, amount))
            : abi.encodeCall(asset.transfer, (to, amount));
        vm.prank(_actor(delegated ? j : i));
        (bool ok, bytes memory data) = address(asset).call(payload);
        require(ok == allowed, "transfer verdict");
        if (!allowed) return;
        require(abi.decode(data, (bool)));
        if (delegated && limits[i][j] != type(uint256).max) limits[i][j] -= amount;
        units[i] -= amount;
        units[k] += amount;
    }

    function nonVault(uint8 caller, bool minting) external {
        bytes memory payload =
            minting ? abi.encodeCall(asset.mint, (recipient, 0, 1)) : abi.encodeCall(asset.burn, (recipient, 0, 1));
        vm.prank(_actor(caller % 3));
        (bool ok,) = address(asset).call(payload);
        require(!ok, "non-vault supply change");
    }

    function burn(uint8 holder, uint16 seed, bool returning, bool indirect) external {
        uint8 i = holder % 3;
        address sender = _actor(i);
        uint128 amount = seed % 1002;
        bool allowed = !(returning && indirect) && (burns == 0 || block.number - lastBurnBlock >= 4) && amount != 0
            && amount <= units[i];
        bytes memory payload =
            returning ? abi.encodeCall(Gateway.burnToReturn, (amount)) : abi.encodeCall(Gateway.destroy, (amount));
        vm.recordLogs();
        vm.prank(sender, indirect ? address(this) : sender);
        (bool ok,) = address(gateway).call(payload);
        GatewayVm.Log[] memory logs = vm.getRecordedLogs();
        require(ok == allowed, "burn verdict");
        if (!allowed) return;
        lastBurnBlock = block.number;
        ++burns;
        units[i] -= amount;
        if (returning) returned += amount;
        else destroyed += amount;
        bytes32 destination = returning ? bytes32(uint256(uint160(sender))) : bytes32(0);
        require(logs.length == 2 && logs[1].emitter == address(gateway), "burn event");
        require(
            logs[1].topics.length == 2 && logs[1].topics[0] == burnedTopic && uint256(logs[1].topics[1]) == burns,
            "burn sequence"
        );
        require(
            keccak256(logs[1].data)
                == keccak256(abi.encode(returning ? 2 : 3, amount, returning ? 2 : 0, destination, sender)),
            "burn instruction"
        );
    }

    function checkMints() external view {
        uint256 backed = firstAt == 0 ? 0 : 1000;
        if (refilled) backed++;
        require(gateway.totalMinted() == backed, "lock accounting");
    }

    function checkSupply() external view {
        uint256 supply = asset.totalSupply();
        require(supply <= 1000 && supply + returned + destroyed == gateway.totalMinted(), "supply conservation");
    }

    function checkHolders() external view {
        for (uint256 i; i < 3; ++i) {
            require(asset.balanceOf(_actor(i)) == units[i], "holder");
        }
        require(units[0] + units[1] + units[2] == asset.totalSupply(), "unassigned units");
    }

    function checkAllowances() external view {
        for (uint256 i; i < 3; ++i) {
            for (uint256 j; j < 3; ++j) {
                require(asset.allowance(_actor(i), _actor(j)) == limits[i][j], "allowance");
            }
        }
    }

    function checkIndices() external view {
        require(register.consumed(address(gateway), 0) == (firstAt != 0), "first");
        require(register.consumed(address(gateway), 1) == refilled, "second");
        require(!register.consumed(address(asset), 0) && !register.consumed(address(asset), 1), "wrong line");
    }

    function checkMintPace() external view {
        require(register.nextBlock() == (lastMintBlock == 0 ? 0 : lastMintBlock + 2), "register clock");
    }

    function checkBurnPace() external view {
        require(gateway.sequence() == burns, "burn counter");
        require(gateway.nextBurnBlock() == (burns == 0 ? 0 : lastBurnBlock + 4), "burn clock");
    }

    function checkProgress(uint256 minted, uint256 sentBack, uint256 lost) external view {
        require(gateway.totalMinted() == minted && returned == sentBack && destroyed == lost, "trace progress");
    }

    // At the end of every campaign, every modeled holder can return all remaining
    // units without relying on a fresh relay, a new approval or the mint clock.
    function closeOut() external {
        for (uint8 i; i < 3; ++i) {
            if (units[i] == 0) continue;
            require(units[i] <= 1000, "invalid exit amount");
            this.advance(0, 4);
            this.burn(i, uint16(units[i]), true, false);
        }
        require(asset.totalSupply() == 0 && returned + destroyed == gateway.totalMinted(), "incomplete exit");
    }
}

contract GatewayModelTest {
    struct FuzzSelector {
        address addr;
        bytes4[] selectors;
    }
    GatewayBook private book;

    function setUp() external {
        book = new GatewayBook();
        book.setUp();
        book.open();
    }

    function targetContracts() external view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = address(book);
    }

    function afterInvariant() external {
        book.closeOut();
        book.checkHolders();
        book.checkBurnPace();
        book.checkIndices();
        book.checkAllowances();
    }

    function targetSelectors() external view returns (FuzzSelector[] memory list) {
        bytes4[] memory actions = new bytes4[](6);
        actions[0] = book.relay.selector;
        actions[1] = book.advance.selector;
        actions[2] = book.approve.selector;
        actions[3] = book.move.selector;
        actions[4] = book.nonVault.selector;
        actions[5] = book.burn.selector;
        list = new FuzzSelector[](1);
        list[0] = FuzzSelector(address(book), actions);
    }

    struct FuzzArtifactSelector {
        string artifact;
        bytes4[] selectors;
    }

    struct FuzzInterface {
        address addr;
        string[] artifacts;
    }

    // Forge also queries the optional discovery methods. No other targets.
    function targetArtifactSelectors() external pure returns (FuzzArtifactSelector[] memory) {
        return new FuzzArtifactSelector[](0);
    }

    function targetArtifacts() external pure returns (string[] memory) {
        return new string[](0);
    }

    function excludeArtifacts() external pure returns (string[] memory) {
        return new string[](0);
    }

    function excludeContracts() external pure returns (address[] memory) {
        return new address[](0);
    }

    function targetSenders() external pure returns (address[] memory) {
        return new address[](0);
    }

    function excludeSenders() external pure returns (address[] memory) {
        return new address[](0);
    }

    function targetInterfaces() external pure returns (FuzzInterface[] memory) {
        return new FuzzInterface[](0);
    }

    function excludeSelectors() external pure returns (FuzzSelector[] memory) {
        return new FuzzSelector[](0);
    }

    function _reconcile(uint256 minted, uint256 sentBack, uint256 lost) private view {
        book.checkProgress(minted, sentBack, lost);
        book.checkMints();
        book.checkSupply();
        book.checkHolders();
        book.checkAllowances();
        book.checkIndices();
        book.checkMintPace();
        book.checkBurnPace();
    }

    function testRejectedLocksThenRefillAndExit() external {
        book.relay(false, false, 0); // before checkpoint availability
        book.advance(12, 1);
        for (uint8 mode = 1; mode <= 4; ++mode) {
            book.relay(false, true, mode);
            _reconcile(0, 0, 0);
        }
        book.relay(false, false, 0);
        book.relay(false, true, 0); // same lock, different relayer
        book.nonVault(1, true);
        book.nonVault(2, false);
        book.approve(0, 2, 60);
        book.move(0, 2, 255, 50, true); // invalid destination cannot spend allowance
        book.move(0, 2, 1, 50, true);
        book.move(0, 2, 1, 11, true); // exceeds remaining allowance
        book.approve(1, 0, 65535);
        book.move(1, 0, 2, 51, true); // exceeds balance
        book.move(1, 0, 2, 30, true);
        book.move(2, 0, 0, 29, false);
        book.advance(86, 1);
        book.relay(true, false, 0); // register cooldown
        book.burn(2, 1, true, true); // indirect return
        book.burn(2, 1, true, false);
        book.advance(0, 1);
        book.relay(true, true, 0); // 86 seconds is insufficient
        _reconcile(1000, 1, 0);
        book.advance(1, 0);
        book.relay(true, true, 0); // 87 seconds, same block
        book.relay(true, false, 0);
        book.advance(0, 2);
        book.burn(1, 20, false, true); // three blocks after return
        _reconcile(1001, 1, 0);
        book.advance(0, 1);
        book.burn(1, 20, false, true);
        book.advance(0, 4);
        book.burn(0, 980, true, false);
        _reconcile(1001, 981, 20);
    }

    function testFirstLockExpiresUnspent() external {
        book.advance(65535, 1);
        book.relay(false, true, 0);
        _reconcile(0, 0, 0);
    }

    function testLastSecondFirstLockCannotReopenExpiredRefill() external {
        book.advance(65534, 1);
        book.relay(false, false, 0);
        book.burn(0, 1, true, false);
        book.advance(65535, 2);
        book.relay(true, true, 0);
        _reconcile(1000, 1, 0);
    }

    function testElapsedTimeCannotCreateSupplyRoom() external {
        book.advance(12, 1);
        book.relay(false, false, 0);
        book.advance(87, 2);
        book.relay(true, true, 0);
        _reconcile(1000, 0, 0);
        book.burn(0, 1, false, false);
        book.relay(true, true, 0);
        _reconcile(1001, 0, 1);
    }

    function invariant_LocksBackLifetimeMints() external view {
        book.checkMints();
    }

    function invariant_SupplyAndBurnsReconcile() external view {
        book.checkSupply();
    }

    function invariant_HolderBalancesMatch() external view {
        book.checkHolders();
    }

    function invariant_AllowancesMatch() external view {
        book.checkAllowances();
    }

    function invariant_ConsumptionIsLineScoped() external view {
        book.checkIndices();
    }

    function invariant_OnlyMintAdvancesRegisterClock() external view {
        book.checkMintPace();
    }

    function invariant_BurnSequenceAndCooldown() external view {
        book.checkBurnPace();
    }
}
