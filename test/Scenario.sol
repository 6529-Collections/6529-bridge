// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {AssetToken} from "../src/AssetTokens.sol";

/// Solidity fixture only. Fixed CREATE nonces keep EVM addresses reproducible in Python.
contract FixtureFactory {
    function create(bytes memory init) external returns (address instance) {
        assembly ("memory-safe") {
            instance := create(0, add(init, 32), mload(init))
        }
        require(instance != address(0));
    }

    function issue(AssetToken dummy, address holder, uint256 id, uint256 amount) external {
        dummy.mint(holder, id, amount);
    }
}

/// Dummy collection setting. Simulate a refusal, a semantically wrong reply or a large reply.
contract Setting {
    uint256 public setting;
    address public lastCaller;
    uint256 public behavior;

    function simulate(uint256 mode) external {
        behavior = mode;
    }

    function configure(uint256 x) external payable returns (uint256) {
        require(behavior != 1 && msg.value == 17);
        setting = x;
        lastCaller = msg.sender;
        if (behavior == 2) return 0;
        if (behavior == 3) {
            assembly { return(0, 5000) }
        }
        return x;
    }
}
