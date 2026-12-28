// SPDX-License-Identifier: MIT
pragma solidity ^0.8.37;

import {CheckpointBls} from "./r19/CheckpointBls.sol";

interface ReadBytes {
    function readFileBinary(string calldata) external view returns (bytes memory);
}

contract FoldChecks {
    ReadBytes constant VM = ReadBytes(address(uint160(uint256(keccak256("hevm cheat code")))));

    // INSERT_FOLD

    function _input(uint256 n, uint256 marked, uint256 count) private view returns (bytes memory data) {
        bytes memory page = VM.readFileBinary("fixtures/first128");
        require(page.length == 176 * 128 && n > 0 && n <= 128);
        data = new bytes(160 * n);
        for (uint256 i; i < n; ++i) {
            // Exercise the original typed key checks on the same compressed and affine bytes.
            bytes memory pk = this.open(page, i * 176);
            uint256 multiplicity = i == marked ? count : 1;
            assembly ("memory-safe") {
                let dst := add(add(data, 32), mul(i, 160))
                mcopy(dst, add(pk, 32), 128)
                mstore(add(dst, 128), multiplicity)
            }
        }
    }

    function open(bytes calldata page, uint256 index) external view returns (bytes memory) {
        return CheckpointBls.key(page[index:index+48], page[index+80:index+176]);
    }

    function run(bytes memory data) external view returns (bytes memory) {
        _registeredSum(data);
        return data;
    }

    function _msm(bytes memory data) private view returns (bytes memory) {
        (bool success, bytes memory point) = address(0x0c).staticcall(data);
        require(success && point.length == 128);
        return point;
    }

    function _unit(uint256 n) private view {
        bytes memory data = _input(n, n, 1);
        bytes memory afterSum = this.run(data);
        require(afterSum.length == 160);
        require(keccak256(_msm(data)) == keccak256(_msm(afterSum)));
        require(keccak256(afterSum) == keccak256(bytes.concat(_msm(data), bytes32(uint256(1)))));
    }

    function testSmall() external view {
        _unit(1);
        _unit(2);
        _unit(3);
        _unit(7);
    }

    function testPage() external view {
        _unit(31);
        _unit(32);
        _unit(33);
    }

    function testLarge() external view {
        _unit(64);
        _unit(127);
        _unit(128);
    }

    function _unchanged(uint256 index, uint256 count) private view {
        bytes memory data = _input(128, index, count);
        bytes memory afterSum = this.run(data);
        require(keccak256(afterSum) == keccak256(data));
        require(keccak256(_msm(data)) == keccak256(_msm(afterSum)));
    }

    function testFullCounts() external view {
        _unchanged(0, 2);
        _unchanged(69, 3);
        _unchanged(127, type(uint16).max);
    }

    function testOtherCaller() external view {
        bytes memory data = _input(8, 8, 1);
        bytes32 original = keccak256(data);
        _registeredSum(data);
        require(keccak256(data) == original);
    }

    function testSubset() external view {
        bytes memory all = _input(128, 128, 1);
        bytes memory subset = new bytes(4 * 160);
        assembly ("memory-safe") {
            let base := add(all, 32)
            let dst := add(subset, 32)
            mcopy(dst, base, 160)
            mcopy(add(dst, 160), add(base, mul(33, 160)), 160)
            mcopy(add(dst, 320), add(base, mul(71, 160)), 160)
            mcopy(add(dst, 480), add(base, mul(127, 160)), 160)
        }
        bytes memory afterSum = this.run(subset);
        require(afterSum.length == 160 && keccak256(_msm(subset)) == keccak256(_msm(afterSum)));
    }
}
