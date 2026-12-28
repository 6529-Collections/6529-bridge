// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {SLH} from "../src/SLH.sol";

interface CostVm {
    function readFileBinary(string calldata) external view returns (bytes memory);
}

/// Isolated cost experiment. No bridge methods, roots, approvals, assets or releases.
contract Measurement {
    bytes32 constant ROSTER = 0xe93d04b8359ecbd5fab2c69cd7dad52ef8ae374b4293051c64b3f54b4de9b524;
    bytes32 constant LABEL = keccak256("6529.measurement.only.equal.weights.slh-sha2-128s.v1");
    bytes32[392] keys;
    uint256[2] seen;
    uint256 public weight;

    function init(bytes calldata packed) external {
        require(block.chainid == 31337 && keys[0] == 0 && packed.length == 392 * 32 && keccak256(packed) == ROSTER);
        for (uint256 i; i < 392; ++i) {
            keys[i] = bytes32(packed[i * 32:i * 32 + 32]);
        }
    }

    function attest(uint256 start, bytes calldata signatures) external returns (uint256 cost) {
        uint256 before = gasleft();
        uint256 n = signatures.length / 7856;
        require(n > 0 && n <= 8 && start + n <= 392 && signatures.length == n * 7856);
        bytes32 digest = keccak256(abi.encode(LABEL, ROSTER));
        for (uint256 i; i < n; ++i) {
            uint256 k = start + i;
            uint256 bit = uint256(1) << (k % 256);
            require(seen[k / 256] & bit == 0);
            require(SLH.verify(keys[k], digest, signatures[i * 7856:(i + 1) * 7856]));
            seen[k / 256] |= bit;
        }
        weight += n;
        cost = before - gasleft();
    }
}

contract ScaleTest {
    CostVm constant vm = CostVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    Measurement sample;
    event log_named_uint(string key, uint256 val);

    function _slice(bytes memory buf, uint256 offset, uint256 length) private pure returns (bytes memory part) {
        require(offset + length <= buf.length);
        part = new bytes(length);
        assembly ("memory-safe") { mcopy(add(part, 32), add(add(buf, 32), offset), length) }
    }

    function setUp() public {
        sample = new Measurement();
        bytes memory blob = vm.readFileBinary("fixtures/scale.bin");
        require(blob.length == 392 * (32 + 7856));
        sample.init(_slice(blob, 0, 392 * 32));
    }

    function test392IndependentKeys() public {
        bytes memory blob = vm.readFileBinary("fixtures/scale.bin");
        uint256 cost;
        uint256 peak;
        uint256 count;
        uint256 calls;
        while (count < 392) {
            uint256 remaining = (count < 262 ? 262 : 392) - count;
            uint256 n = remaining < 8 ? remaining : 8;
            uint256 gas = sample.attest(count, _slice(blob, 392 * 32 + count * 7856, n * 7856));
            if (gas > peak) peak = gas;
            cost += gas;
            count += n;
            calls++;
            require(sample.weight() == count);
            if (count == 262) {
                require(count * 3 > 2 * 392 && (count - 1) * 3 <= 2 * 392);
                emit log_named_uint("262 signatures, internal gas", cost);
                emit log_named_uint("calls through threshold", calls);
            }
        }
        emit log_named_uint("392 signatures, internal gas", cost);
        emit log_named_uint("largest batch, internal gas", peak);
        emit log_named_uint("calls through full roster", calls);
    }
}
