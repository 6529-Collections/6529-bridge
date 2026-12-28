// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// Fixture target with a controlled failure for retry tests.
contract NetworkCounter {
    uint256 public count;
    bool public paused;

    function setPaused(bool value) external {
        paused = value;
    }

    function increment() external {
        require(!paused && msg.sender == 0x1919191919191919191919191919191919191919);
        ++count;
    }
}
