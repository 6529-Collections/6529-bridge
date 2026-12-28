// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IR20Roots} from "./IR20Roots.sol";
import {R20Weights} from "./R20Weights.sol";
import {R20FirstWeights, IR20LegacyKeys} from "./R20FirstWeights.sol";

/// Fixed test data only. No setter, sender selection or arbitrary commitment.
contract Cases is IR20Roots, IR20LegacyKeys {
    bytes32 private constant K = keccak256("synthetic keys");

    constructor(uint256 target) {
        require(target == 31337 && block.chainid == target);
    }

    function bootstrap() external pure override(IR20Roots, IR20LegacyKeys) returns (bytes32) {
        return keccak256("synthetic");
    }

    function keys(uint32 day) external pure returns (bytes32, uint32) {
        require(day == 0 || day == 1);
        return (K, 3);
    }

    function table(uint32 day) external pure returns (bytes32, bytes32, uint32, uint64, uint64, uint64) {
        bytes memory data = abi.encodePacked(uint64(0), uint8(0), uint64(10), uint8(1), uint64(15), uint8(2));
        if (day == 1) return (K, keccak256(data), 3, 25, 15, 10);
        if (day == 2) return (K, keccak256(data), 3, 25, 15, 10);
        if (day == 3) return (bytes32(uint256(9)), keccak256(data), 3, 25, 15, 10);
        if (day == 4) return (K, keccak256(data), 2, 25, 15, 10);
        if (day == 5) return (K, keccak256(data), 3, 25, 15, 10);
        if (day == 6) return (K, keccak256(data), 3, 21, 15, 10);
        if (day == 7) return (K, keccak256(data), 3, 25, 14, 10);
        if (day == 8) return (K, keccak256(data), 3, 25, 15, 11);
        if (day == 9) return (K, keccak256(new bytes(27)), 3, 0, 0, 0);
        data[26] = 0x03;
        if (day == 10) return (K, keccak256(data), 3, 25, 15, 10);
        data[26] = 0x04;
        if (day == 11) return (K, keccak256(data), 3, 25, 0, 10);
        data[26] = 0x00;
        if (day == 12) return (K, keccak256(data), 3, 25, 0, 10);
        if (day == 13) return (K, keccak256(data), 0, 0, 0, 0);
        revert();
    }
}

contract R20WeightsTest {
    Cases private sample;
    R20Weights private consumer;
    bytes private good;

    function setUp() external {
        sample = new Cases(31337);
        consumer = new R20Weights(sample, sample.bootstrap(), address(sample).codehash);
        good = abi.encodePacked(uint64(0), uint8(0), uint64(10), uint8(1), uint64(15), uint8(2));
    }

    function testWeights() external {
        consumer.open(2, good);
        (uint32 count, uint64 w, uint64 x, uint64 f) = consumer.totals(2);
        require(count == 3 && w == 25 && x == 15 && f == 10);
        (uint64 weight, bool first, bool active) = consumer.row(2, 0);
        require(weight == 0 && !first && !active);
        (weight, first, active) = consumer.row(2, 1);
        require(weight == 10 && first && !active);
        (weight, first, active) = consumer.row(2, 2);
        require(weight == 15 && !first && active);
        require(keccak256(consumer.packed(2)) == keccak256(good));
        try consumer.row(2, 3) {
            revert();
        } catch {}
        try consumer.open(2, good) {
            revert();
        } catch {}
    }

    function testClosedTable() external {
        bytes memory rows = good;
        rows[26] = 0;
        consumer.open(12, rows);
        (uint32 count, uint64 w, uint64 x, uint64 f) = consumer.totals(12);
        require(count == 3 && w == 25 && x == 0 && f == 10);
    }

    function _refuse(uint32 day, bytes memory rows) internal {
        try consumer.open(day, rows) {
            revert();
        } catch {}
        try consumer.totals(day) {
            revert();
        } catch {}
    }

    function testReject() external {
        _refuse(1, good);
        _refuse(2, new bytes(26));
        _refuse(2, new bytes(27));
        for (uint32 d = 3; d <= 8; ++d) {
            _refuse(d, good);
        }
        _refuse(9, new bytes(27));
        bytes memory rows = good;
        rows[26] = 0x03;
        _refuse(10, rows);
        rows[26] = 0x04;
        _refuse(11, rows);
        _refuse(13, new bytes(0));
    }

    function testFirst() external {
        bytes32 code = address(sample).codehash;
        R20FirstWeights first = new R20FirstWeights(sample, sample.bootstrap(), code, sample, code, 0);
        first.open(1, good);
        first.open(2, good);
        require(keccak256(first.packed(1)) == keccak256(first.packed(2)));
    }

    function testPins() external {
        bytes32 code = address(sample).codehash;
        try new R20Weights(sample, bytes32(uint256(1)), code) {
            revert();
        } catch {}
        try new R20Weights(sample, sample.bootstrap(), bytes32(uint256(1))) {
            revert();
        } catch {}
        try new R20FirstWeights(sample, sample.bootstrap(), code, sample, bytes32(uint256(1)), 0) {
            revert();
        } catch {}
    }
}
