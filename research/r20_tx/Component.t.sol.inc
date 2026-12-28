// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {R20Tx} from "../src/R20Tx.sol";

interface ComponentVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
}

/// This test runs only in the private scratch project prepared by component.py.
contract ComponentTest {
    struct Item {
        bytes raw;
        bytes32 network;
        bytes32 id;
        bytes signatures;
        bytes32 expectedLeaf;
    }

    function leaf(Item calldata item) external pure returns (bytes32) {
        return R20Tx.leaf(item.raw, 20, item.network, item.id, item.signatures);
    }

    function testSignedItemsIncludingChargedRepeat() public view {
        ComponentVm vm = ComponentVm(address(uint160(uint256(keccak256("hevm cheat code")))));
        Item[] memory items = abi.decode(vm.readFileBinary("fixtures/items.abi"), (Item[]));
        require(items.length == 4);
        for (uint256 i; i < items.length; ++i) {
            require(this.leaf(items[i]) == items[i].expectedLeaf);
        }
    }
}
