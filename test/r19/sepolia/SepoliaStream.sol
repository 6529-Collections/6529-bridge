// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PostGapReplay} from "../CheckedScheduleFixture.sol";
import {IdentityReader} from "../../../src/r19/IdentityReader.sol";

/// Public test keys can sign multiple branches. Only this experiment's
/// publisher can advance the feed. Every new block must still verify.
contract SepoliaStream is PostGapReplay {
    address public immutable publisher;

    constructor() PostGapReplay(0xd80d275e45245feee8f7241ed23fcc789f1d1a8c9e2bffb54df50e2357627436, type(uint64).max) {
        publisher = msg.sender;
    }

    function destinationChain() public pure override returns (uint256) {
        return 11155111;
    }

    function checkBranch(uint64, bytes32) internal view override {
        if (msg.sender != publisher) revert WrongProfile();
    }

    function relayBatch(Frame[] calldata frames) external {
        if (frames.length == 0 || frames.length > 6) revert WrongProfile();
        for (uint256 i; i < frames.length; ++i) {
            relay(frames[i]);
        }
    }
}

/// Publish NIC for one test wallet at the latest accepted checkpoint.
/// The source clock runs at an accelerated rate. No real-time age promise.
contract SepoliaNic {
    error WrongObservation();

    address public constant WALLET = 0x5C1300eD5c1b87E373C74c59140477BD23663251;
    SepoliaStream public immutable feed;
    IdentityReader public immutable reader;
    bytes32 public lastRoot;
    uint64 public lastHeight;
    int128 public lastNic;

    event Observed(uint64 indexed height, bytes32 indexed root, bytes32 indexed principal, int128 nic, bool qualifies);

    constructor(SepoliaStream source) {
        if (block.chainid != 11155111 || source.destinationChain() != block.chainid) revert WrongObservation();
        feed = source;
        reader = new IdentityReader(source, source.NETWORK());
    }

    function observe(bytes32 root, uint64 height, IdentityReader.Proofs calldata proofs) external {
        if (height <= lastHeight || root != feed.latest(feed.NETWORK())) revert WrongObservation();
        IdentityReader.Result memory result = reader.historical(root, height, WALLET, 2, bytes32(0), proofs);
        if (!result.bound || result.status != 1 || !result.present) revert WrongObservation();
        lastRoot = root;
        lastHeight = height;
        lastNic = result.total;
        emit Observed(height, root, result.principal, result.total, result.total >= 31);
    }

    /// Never carry a prior decision forward across a newer accepted checkpoint.
    function atTip() external view returns (uint64 height, int128 nic, bool qualifies) {
        if (lastHeight == 0 || lastRoot != feed.latest(feed.NETWORK())) revert WrongObservation();
        return (lastHeight, lastNic, lastNic >= 31);
    }
}
