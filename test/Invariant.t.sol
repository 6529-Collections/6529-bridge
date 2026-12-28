// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Scenario} from "./Integration.t.sol";
import {AssetVault} from "../src/AssetVault.sol";
import {Asset20, Asset721, Asset1155} from "../src/AssetTokens.sol";
import {Message, Proof} from "../src/BridgeTypes.sol";

/// Start with four verified synthetic certificates. Track the ten possible terminal
/// decisions and both holders' balances separately from the contracts.
contract SettlementHandler is Scenario {
    address private constant OTHER = address(0xCAFE);
    bytes[10] private claims;
    uint8[10] private outcome; // 0 pending, 1 delivered, 2 expired
    uint256[7] private free;
    uint256[7] private otherBalance;
    uint256[7] private deposits;
    uint256 private steps;
    uint256 private deferred;
    uint256 private moved;
    uint256 private returned;
    bool private failedReply;

    function setUp() public override {
        super.setUp();
        _through(4);
        for (uint256 i; i < claims.length; ++i) {
            (Message memory m, Proof memory p, bytes memory payload) = _claim(i);
            claims[i] = abi.encode(m, p, payload);
            assert(m.deadline == (i < 8 ? 150 : 103));
        }
        for (uint256 i; i < 4; ++i) {
            deposits[i] = 1;
        }
    }

    function _attempt(uint256 i, uint256 mode) private {
        (Message memory m, Proof memory p, bytes memory payload) = abi.decode(claims[i], (Message, Proof, bytes));
        bool fresh = outcome[i] == 0;
        bool ok;
        if (mode == 1) {
            (ok,) = address(bridge).call(abi.encodeCall(bridge.expire, (m, p)));
            assert(ok == (fresh && block.number > m.deadline));
            if (ok) outcome[i] = 2;
        } else if (mode == 2) {
            (ok,) = address(bridge).call(abi.encodeCall(bridge.consume, (m, p)));
            assert(!ok);
        } else {
            if (mode == 3) p.siblings[0] ^= bytes32(uint256(1));
            if (mode == 4) {
                payload[payload.length - 1] ^= bytes1(uint8(1));
                m.payloadHash = keccak256(payload);
            }
            if (i == 7) {
                (ok,) = address(action).call(abi.encodeCall(action.execute, (m, p, payload)));
            } else {
                (ok,) = m.adapter.call(abi.encodeCall(AssetVault.deliver, (m, p, payload)));
            }
            assert(ok == (mode == 0 && fresh && block.number <= m.deadline));
            if (ok) {
                outcome[i] = 1;
                if (i < 7) free[i] += qty[i];
            }
        }
    }

    function _move(uint256 i, uint256 seed) private {
        if (free[i] == 0) return;
        bool back = otherBalance[i] > 0 && (seed % 2 == 0 || otherBalance[i] == free[i]);
        address from = back ? OTHER : HOLDER;
        address to = back ? HOLDER : OTHER;
        uint256 balance = back ? otherBalance[i] : free[i] - otherBalance[i];
        uint256 amount = seed % balance + 1;
        address token = vault[i].token();
        vm.prank(from);
        if (i == 1 || i == 4) assert(Asset20(token).transfer(to, amount));
        else if (i == 2 || i == 5) Asset721(token).safeTransferFrom(from, to, id[i]);
        else Asset1155(token).safeTransferFrom(from, to, id[i], amount, "");
        otherBalance[i] = back ? otherBalance[i] - amount : otherBalance[i] + amount;
        ++moved;
    }

    function _return(uint256 i, uint256 seed, bool tooMuch) private {
        bool second = otherBalance[i] > 0 && (seed % 2 == 0 || otherBalance[i] == free[i]);
        address from = second ? OTHER : HOLDER;
        uint256 balance = second ? otherBalance[i] : free[i] - otherBalance[i];
        uint256 amount = (tooMuch || balance == 0) ? balance + 1 : seed % balance + 1;
        AssetVault v = vault[i];
        address token = v.token();
        vm.startPrank(from);
        if (i == 1) assert(Asset20(token).approve(address(v), amount));
        else if (i == 2) Asset721(token).setApprovalForAll(address(v), true);
        else if (i == 3) Asset1155(token).setApprovalForAll(address(v), true);
        (bool ok,) = address(v).call{value: i == 0 ? amount : 0}(abi.encodeCall(v.deposit, (ACCOUNT, id[i], amount)));
        vm.stopPrank();
        assert(ok == (amount <= balance));
        if (ok) {
            free[i] -= amount;
            if (second) otherBalance[i] -= amount;
            ++deposits[i];
            ++returned;
        }
    }

    /// A fixed opening ensures progress. Entropy changes delivery order,
    /// the deferred asset, holder, amounts and later choices on each run.
    function step(uint256 seed) external {
        uint256 n = ++steps;
        if (n == 1) {
            deferred = 1 + seed % 6;
            _attempt(seed % 7, 3);
        } else if (n == 2) {
            _attempt(seed % 7, 4);
        } else if (n == 3) {
            _attempt(seed % 7, 2);
        } else if (n == 4) {
            target.simulate(1 + seed % 3);
            _attempt(7, 5);
            target.simulate(0);
            failedReply = true;
        } else if (n == 5) {
            _attempt(7, 0);
        } else if (n == 6) {
            _attempt(8, 1);
        } else if (n == 7) {
            _attempt(9, 0);
        } else if (n == 8) {
            _attempt(7, 0);
        } else if (n <= 14) {
            uint256 i = seed % 7;
            while (i == deferred || outcome[i] != 0) i = (i + 1) % 7;
            _attempt(i, 0);
        } else if (n == 15) {
            _return(0, seed, false);
        } else if (n == 16) {
            _move(deferred == 1 ? 4 : 1, seed);
        } else if (n == 31) {
            vm.roll(151);
            _attempt(deferred, 1);
        } else if (n == 32) {
            _attempt(deferred, 0);
        } else {
            uint256 choice = seed % 9;
            uint256 i = (seed >> 8) % 10;
            if (choice < 5) {
                if (i == deferred && n < 31 && choice == 0) choice = 3;
                _attempt(i, choice);
            } else if (choice < 7) {
                _move(1 + i % 6, seed >> 16);
            } else {
                _return(i % 7, seed >> 16, choice == 8);
            }
        }
    }

    function assertState() public view {
        assert(bridge.finalized() == 3 && bridge.justified() == 4);
        for (uint256 i; i < claims.length; ++i) {
            address adapter = i < 7 ? address(vault[i]) : i == 7 ? address(action) : address(vault[i == 8 ? 3 : 6]);
            assert(bridge.spent(adapter, i < 8 ? 1 : 2) == (outcome[i] != 0));
        }
        bool executed = outcome[7] == 1;
        assert(address(action).balance == (executed ? 0 : 17));
        assert(address(target).balance == (executed ? 17 : 0));
        assert(target.setting() == (executed ? 6529 : 0));
        assert(target.lastCaller() == (executed ? address(action) : address(0)));

        for (uint256 i; i < 7; ++i) {
            AssetVault v = vault[i];
            address token = v.token();
            uint256 initial = i == 3 ? 18 : qty[i];
            uint256 custody = i < 4 ? initial - free[i] : 0;
            assert(v.lastNonce() == deposits[i]);
            assert(v.escrow(id[i]) == custody);
            assert(v.issued(id[i]) == (i < 4 ? 0 : free[i]));
            uint256 a = free[i] - otherBalance[i];
            uint256 b = otherBalance[i];
            if (i == 0) {
                assert(address(v).balance == custody && HOLDER.balance == a);
            } else if (i == 1 || i == 4) {
                Asset20 coin = Asset20(token);
                assert(coin.balanceOf(HOLDER) == a && coin.balanceOf(OTHER) == b);
                assert(coin.balanceOf(address(v)) == custody && coin.totalSupply() == custody + free[i]);
            } else if (i == 2 || i == 5) {
                Asset721 nft = Asset721(token);
                assert(nft.balanceOf(HOLDER) == a && nft.balanceOf(OTHER) == b && nft.balanceOf(address(v)) == custody);
                (bool exists, bytes memory result) = token.staticcall(abi.encodeCall(nft.ownerOf, (id[i])));
                assert(exists == (custody + free[i] == 1));
                if (exists) assert(abi.decode(result, (address)) == (a == 1 ? HOLDER : b == 1 ? OTHER : address(v)));
            } else {
                Asset1155 editions = Asset1155(token);
                assert(editions.balanceOf(HOLDER, id[i]) == a && editions.balanceOf(OTHER, id[i]) == b);
                assert(editions.balanceOf(address(v), id[i]) == custody);
                assert(editions.totalSupply(id[i]) == custody + free[i]);
            }
        }
    }

    function assertActivity() external view {
        assert(steps >= 32 && failedReply && moved > 0 && returned > 0);
        assert(outcome[deferred] == 2 && outcome[7] == 1 && outcome[8] == 2);
        for (uint256 i; i < 7; ++i) {
            assert(i == deferred || outcome[i] == 1);
        }
    }
}

contract BridgeInvariantTest {
    struct FuzzSelector {
        address addr;
        bytes4[] selectors;
    }

    struct FuzzArtifactSelector {
        string artifact;
        bytes4[] selectors;
    }

    struct FuzzInterface {
        address addr;
        string[] artifacts;
    }

    SettlementHandler private handler;

    function setUp() external {
        handler = new SettlementHandler();
        handler.setUp();
        handler.assertState();
    }

    function targetContracts() external view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = address(handler);
    }

    function targetSelectors() external view returns (FuzzSelector[] memory targets) {
        bytes4[] memory selectors = new bytes4[](1);
        selectors[0] = SettlementHandler.step.selector;
        targets = new FuzzSelector[](1);
        targets[0] = FuzzSelector(address(handler), selectors);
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

    function invariant_assetsReplayAndAtomicity() external view {
        handler.assertState();
    }

    function afterInvariant() external view {
        handler.assertActivity();
        handler.assertState();
    }

    function testOpeningReachesTerminalOutcomes() external {
        for (uint256 i; i < 64; ++i) {
            handler.step(uint256(keccak256(abi.encode(i))));
            handler.assertState();
        }
        handler.assertActivity();
    }
}
