// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {SepoliaStream} from "./SepoliaStream.sol";
import {IdentityReader} from "../../../src/r19/IdentityReader.sol";

/// Synthetic trial only. Map the signed source clock onto the agreed wall
/// schedule for this run. Neither delivery nor publication restarts the clock.
contract FreshNic {
    error WrongObservation();
    error Expired();
    error FutureCheckpoint();

    address public constant WALLET = 0x5C1300eD5c1b87E373C74c59140477BD23663251;
    uint64 public constant MAX_AGE = 180;
    uint64 public constant SECONDS_PER_SLOT = 8;
    SepoliaStream public immutable feed;
    IdentityReader public immutable reader;
    uint64 public immutable start;
    uint64 private immutable nativeStart;
    bytes32 public lastRoot;
    uint64 public lastHeight;
    uint64 public scheduledAt;
    int128 private rating;

    event Observed(uint64 indexed height, bytes32 indexed root, bytes32 indexed principal, int128 nic, bool qualifies);

    constructor(SepoliaStream source, uint64 start_) {
        if (block.chainid != 11155111 || source.destinationChain() != block.chainid || start_ == 0) {
            revert WrongObservation();
        }
        feed = source;
        reader = new IdentityReader(source, source.NETWORK());
        start = start_;
        nativeStart = (source.START() + source.firstSlot() * source.SLOT()) / 1000;
    }

    function requireFresh(uint64 scheduled) private view {
        if (scheduled > block.timestamp) revert FutureCheckpoint();
        if (block.timestamp - scheduled > MAX_AGE) revert Expired();
    }

    function observe(bytes32 root, uint64 height, IdentityReader.Proofs calldata proofs) external {
        if (height <= lastHeight || root != feed.latest(feed.NETWORK())) revert WrongObservation();
        IdentityReader.Result memory result = reader.historical(root, height, WALLET, 2, bytes32(0), proofs);
        if (!result.bound || result.status != 1 || !result.present || result.sourceTime < nativeStart) {
            revert WrongObservation();
        }
        uint64 elapsed = result.sourceTime - nativeStart;
        if (elapsed % 1 hours != 0) revert WrongObservation();
        uint64 scheduled = start + elapsed / 1 hours * SECONDS_PER_SLOT;
        requireFresh(scheduled);
        scheduledAt = scheduled;
        lastRoot = root;
        lastHeight = height;
        rating = result.total;
        emit Observed(height, root, result.principal, result.total, result.total >= 31);
    }

    function atTip() external view returns (uint64 height, int128 nic, bool qualifies) {
        if (lastHeight == 0 || lastRoot != feed.latest(feed.NETWORK())) revert WrongObservation();
        requireFresh(scheduledAt);
        return (lastHeight, rating, rating >= 31);
    }
}
