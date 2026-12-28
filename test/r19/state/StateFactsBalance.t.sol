// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFacts} from "./StateFacts.sol";
import {CheckedAppView} from "./Examples.t.sol";
import {CheckedAssetsFixture} from "../CheckedAssetsFixture.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";

/// Read-only checks over the separate Rule 19 signed asset history. The replay
/// pins the post-gap branch and accepts synthetic Ethereum inputs. No vault,
/// token, payment or transfer is created or called by this test.
contract StateFactsBalanceTest is CheckedAssetsFixture {
    // CheckedAppView profile for the history from slot 432 to 490.
    bytes32 private constant PIN = 0x72eff3e0fc6dbb607f2a25ee9f132ba23c9602130619da143655c7699687d484;
    bytes32 private constant ROOT = 0xfc10bb1ea98558496e65a24fe04441eb17930f6787f03e626f093e71f4c11bb8;
    bytes32 private constant WALLET = bytes32(uint256(uint160(0x2222222222222222222222222222222222222222)));
    bytes32 private constant ASSET = 0x805b35235135136ad5839eac3681ad25542413fad4eb1b6d19e9f491d047872e;
    bytes32 private constant LOCK = 0x6ba3818020cfa4a211193acb30cc6a05e329b4e9e2325b1f34ff5e82c1fb3f60;

    function testSignedAddressBalanceAfterNativeFinality() public {
        loadAssetsHistory();
        CheckedAppView source = new CheckedAppView(replay, frameAt(472).state);
        StateFacts reader = new StateFacts(source, PIN);
        bytes memory wallet = cpVm.parseJsonBytes(historyJson, ".blocks[40].proofs.burnerBalance");
        bytes memory locked = cpVm.parseJsonBytes(historyJson, ".blocks[40].proofs.lockProof");
        replayThroughSlot(479);
        cpVm.expectRevert(CheckedAppView.NotCurrent.selector);
        reader.balance(ROOT, 2, WALLET, ASSET, wallet);

        replayThroughSlot(480);
        require(source.latest().height == 48 && source.latest().epoch == 236);
        (uint128 amount, bool present) = reader.balance(ROOT, 2, WALLET, ASSET, wallet);
        require(present && amount == 15);
        (bool stored, bytes memory raw) = reader.value(ROOT, abi.encodePacked(hex"090115", LOCK, ASSET), locked);
        require(stored && keccak256(raw) == keccak256(abi.encodePacked(hex"09010001", uint128(85))));
        cpVm.expectRevert(StateProof.WrongKey.selector);
        reader.balance(ROOT, 2, WALLET, ASSET, locked);
        cpVm.expectRevert(StateFacts.WrongQuery.selector);
        reader.balance(ROOT, 0x15, LOCK, ASSET, locked);

        replayThroughSlot(482);
        cpVm.expectRevert(CheckedAppView.NotCurrent.selector);
        reader.balance(ROOT, 2, WALLET, ASSET, wallet);
    }
}
