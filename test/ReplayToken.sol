// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// No constructor state. Only used in the offline execution rehearsal.
contract ReplayToken {
    mapping(address => uint256) public balanceOf;

    function seed(address account, uint256 amount) external {
        balanceOf[account] = amount;
    }

    function transfer(address to, uint256 amount) external returns (bool) {
        balanceOf[msg.sender] -= amount;
        balanceOf[to] += amount;
        return true;
    }
}
