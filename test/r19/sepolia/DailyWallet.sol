// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox} from "../../../src/Outbox.sol";
import {WalletTdhReader} from "../../../src/r19/WalletTdhReader.sol";
import {DailySynchronized} from "./DailySynchronized.sol";

/// Check native list and header encodings. The caller must authenticate the day.
library DailyProof {
    error WrongHeader();
    error WrongWallet();

    bytes32 private constant CYCLE = keccak256("6529.TdhCycleRoot.v1");
    bytes32 private constant WALLET = keccak256("6529.TdhWalletLeaf.v1");
    bytes32 private constant ROOT = keccak256("6529.TdhWalletRoot.v1");

    struct Header {
        bytes32 tdhRuleId;
        uint64 cutoffTime;
        uint32 walletCount;
        uint32 identityCount;
        bytes32 tokenRoot;
        uint32 tokenCount;
    }

    struct Opening {
        WalletTdhReader.Standing standing;
        uint32 index;
        bytes32[] siblings;
    }

    function checkHeader(bytes32 network, DailySynchronized.Day calldata d, Header calldata h) internal pure {
        if (network == 0 || d.day > type(uint32).max || d.boundary != d.day * 1 days || h.cutoffTime >= d.boundary) {
            revert WrongHeader();
        }
        bytes32 cycle = keccak256(
            abi.encode(
                CYCLE,
                network,
                d.day,
                d.boundary,
                h.tdhRuleId,
                d.cutoff,
                d.cutoffHash,
                h.cutoffTime,
                d.walletRoot,
                h.walletCount,
                h.identityCount,
                d.totalTdh,
                h.tokenRoot,
                h.tokenCount
            )
        );
        if (cycle != d.cycle) revert WrongHeader();
    }

    function checkWallet(DailySynchronized.Day calldata d, Header calldata h, address wallet, Opening calldata proof)
        internal
        pure
    {
        bytes32 item = keccak256(abi.encode(WALLET, wallet, proof.standing));
        if (
            proof.standing.walletCount == 0 || proof.index >= h.walletCount
                || Outbox.openClass(ROOT, item, proof.index, h.walletCount, proof.siblings) != d.walletRoot
        ) revert WrongWallet();
    }
}

interface IDailyFeed {
    function latest() external view returns (bytes32);
    function network() external view returns (bytes32);
}

/// Read the most recently accepted local day, even if the feed has stalled.
/// This does not establish current balances, block inclusion or finality.
contract DailyWallet {
    error WrongFeed();
    error WrongDay();

    IDailyFeed public immutable feed;
    bytes32 public immutable network;

    constructor(address source) {
        if (block.chainid != 31337 || source.code.length == 0) revert WrongFeed();
        feed = IDailyFeed(source);
        network = feed.network();
        if (network == 0) revert WrongFeed();
    }

    function atLatest(
        DailySynchronized.Day calldata d,
        DailyProof.Header calldata h,
        address wallet,
        DailyProof.Opening calldata proof
    ) external view returns (WalletTdhReader.Standing memory) {
        if (block.chainid != 31337 || feed.network() != network) revert WrongFeed();
        bytes32 latest = feed.latest();
        if (latest == 0 || latest != keccak256(abi.encode(d))) revert WrongDay();
        DailyProof.checkHeader(network, d, h);
        DailyProof.checkWallet(d, h, wallet, proof);
        return proof.standing;
    }
}
