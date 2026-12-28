// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

interface DutyCache {
    function slice(uint64 slot, bytes32 mix, uint32 offset) external view returns (bytes32);
    function indices(uint64 slot, bytes32 mix) external view returns (bytes32);
}

/// Local comparison only. Each eth_call begins with cold addresses/slots.
/// Includes the loop, call and digest fold. Excludes transaction overhead.
contract DrawReads {
    constructor() {
        require(block.chainid == 31337);
    }

    function measure(DutyCache source, uint64 slot, bytes32 mix, uint32 count)
        external
        view
        returns (uint256 cost, bytes32 result)
    {
        uint256 before = gasleft();
        if (count == 0) {
            result = source.indices(slot, mix);
        } else {
            for (uint32 i; i < count; i += 200) {
                result = keccak256(abi.encode(result, source.slice(slot, mix, i)));
            }
        }
        cost = before - gasleft();
    }
}
