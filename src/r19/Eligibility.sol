// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IdentityReader} from "./IdentityReader.sol";

/// One local campaign per instance. A claim records participation and has no monetary value.
/// The reader and its checkpoint source are fixed at construction.
contract Eligibility {
    error InvalidPolicy();
    error WrongSnapshot();
    error Ineligible();
    error AlreadyClaimed();

    event Claimed(
        bytes32 indexed action,
        bytes32 indexed principal,
        address indexed wallet,
        bytes32 blockRoot,
        uint64 height,
        uint64 sourceTime
    );

    IdentityReader public immutable reader;
    bytes32 public immutable action;
    uint8 public immutable matter;
    bytes32 public immutable category;
    int128 public immutable minimum;
    bytes32 public immutable snapshot;
    uint64 public immutable maxAge;
    mapping(bytes32 principal => address wallet) public claimedBy;

    /// Select either a fixed historical root or the latest root with a positive age limit in seconds.
    /// Matter 2 is NIC (zero category). Matter 1 is REP (ALL or one specific category).
    constructor(
        IdentityReader reader_,
        bytes32 action_,
        uint8 matter_,
        bytes32 category_,
        int128 minimum_,
        bytes32 snapshot_,
        uint64 maxAge_
    ) {
        bool supported = (matter_ == 2 && category_ == 0) || (matter_ == 1 && category_ != 0);
        if (
            block.chainid != 31337 || address(reader_).code.length == 0 || action_ == 0 || !supported
                || (snapshot_ == 0) == (maxAge_ == 0)
        ) revert InvalidPolicy();
        reader = reader_;
        action = action_;
        matter = matter_;
        category = category_;
        minimum = minimum_;
        snapshot = snapshot_;
        maxAge = maxAge_;
    }

    /// Anyone can reproduce the threshold decision, even after a claim.
    /// A missing witness reverts. Proven absence never qualifies, even for a zero minimum.
    function preview(address wallet, bytes32 blockRoot, uint64 height, IdentityReader.Proofs calldata proofs)
        public
        view
        returns (IdentityReader.Result memory result, bool qualifies)
    {
        if (snapshot == 0) {
            result = reader.current(blockRoot, height, wallet, matter, category, proofs, maxAge);
        } else {
            if (blockRoot != snapshot) revert WrongSnapshot();
            result = reader.historical(blockRoot, height, wallet, matter, category, proofs);
        }
        qualifies =
            wallet != address(0) && result.bound && result.status == 1 && result.present && result.total >= minimum;
    }

    function claim(bytes32 blockRoot, uint64 height, IdentityReader.Proofs calldata proofs) external {
        (IdentityReader.Result memory result, bool qualifies) = preview(msg.sender, blockRoot, height, proofs);
        if (!qualifies) revert Ineligible();
        if (claimedBy[result.principal] != address(0)) revert AlreadyClaimed();
        claimedBy[result.principal] = msg.sender;
        emit Claimed(action, result.principal, msg.sender, result.blockRoot, result.height, result.sourceTime);
    }
}
