// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PairWeights, IPairPlan} from "./PairWeights.sol";
import {PairBook} from "./PairBook.sol";
import {Weighted} from "../r20_draw/EpochDraw.sol";

interface IClockPlan is IPairPlan {
    function firstSlot(uint32 day) external view returns (uint64);
    function network() external view returns (bytes32);
}

/// Separate timing experiment only. First seed is from the sealed comparison.
/// Later seeds are illustrative, never inputs to a verifier or authorizer.
contract PairDraw {
    error WrongWindow();

    struct Winner {
        uint32 index;
        bytes32 keyId;
        bytes32 account;
    }

    PairWeights private immutable weights;
    PairBook private immutable book;
    bytes32 private immutable network;
    bytes32 private immutable firstSeed;
    uint32 private immutable origin;
    uint64 private immutable startEpoch;

    constructor(PairWeights table, bytes32 expected, uint32 firstDay, bytes32 seed) {
        if (block.chainid != 31337 || address(table).codehash != expected || seed == 0) revert WrongWindow();
        weights = table;
        book = PairBook(address(table.book()));
        IClockPlan p = IClockPlan(address(table.plan()));
        network = p.network();
        uint64 slot = p.firstSlot(firstDay);
        if (slot % 8 != 0 || p.firstSlot(firstDay + 1) != slot + 288) revert WrongWindow();
        origin = firstDay;
        startEpoch = slot / 8;
        firstSeed = seed;
    }

    function batch(uint32 day, uint32 identityDay, uint64 epoch) external view returns (Winner[8] memory result) {
        if (day < origin || identityDay > day) revert WrongWindow();
        uint256 slot = IClockPlan(address(weights.plan())).firstSlot(day);
        if (slot % 8 != 0 || epoch < slot / 8 || epoch >= slot / 8 + 36) revert WrongWindow();
        (, bytes32 pairs, uint32 count) = weights.identities(day);
        (, bytes32 verified, uint32 length) = book.identities(identityDay);
        (, uint64 total, uint64 active, uint64 first) = weights.totals(day);
        if (pairs != verified || count != length || total != active || total == 0 || first != 0) revert WrongWindow();
        bytes32 seed =
            epoch == startEpoch ? firstSeed : keccak256(abi.encode(keccak256("ProjectedSeed"), firstSeed, epoch));
        uint256[8] memory ranks;
        for (uint256 j; j < 8; ++j) {
            ranks[j] = uint256(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, 8 * epoch + j, seed)))
                % total;
        }
        uint256[8] memory positions = Weighted.merge(weights.packed(day), count, ranks);
        for (uint256 j; j < 8; ++j) {
            uint32 i = uint32(positions[j]);
            (bytes32 id, bytes32 acct) = book.pairAt(identityDay, i);
            result[j] = Winner(i, id, acct);
        }
    }
}
