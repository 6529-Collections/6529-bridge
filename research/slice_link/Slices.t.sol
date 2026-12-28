// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Slices} from "./Slices.sol";

/// Byte layout tests. No key material, role verification or state claims.
contract SliceWireTest {
    struct Input {
        uint32[] voters;
        bytes32[] hashes;
        bytes32[] pages;
        bytes payload;
        uint32 start;
    }

    function checkPage(Input calldata data) external pure {
        bytes32 expected = Slices.commit(data.voters, data.hashes);
        (uint32[] memory voters, bytes[] memory signatures) =
            Slices.open(expected, uint32(data.voters.length), data.start, data.pages, data.payload);
        require(voters.length == signatures.length);
        for (uint256 i; i < voters.length; ++i) {
            require(voters[i] == data.voters[data.start + i]);
            require(keccak256(signatures[i]) == data.hashes[data.start + i]);
        }
    }

    /// Build a separate reference digest for each page from its tuples.
    function _make(uint32 count, uint32 start) private pure returns (Input memory d) {
        d.voters = new uint32[](count);
        d.hashes = new bytes32[](count);
        d.pages = new bytes32[]((count + 31) / 32);
        d.start = start;
        bytes memory raw = new bytes(2264);
        d.payload = new bytes((count - start > 32 ? 32 : count - start) * 2266);
        for (uint32 page; page < d.pages.length; ++page) {
            uint32 base = page * 32;
            uint32 n = count - base < 32 ? count - base : 32;
            uint32[] memory indices = new uint32[](n);
            bytes32[] memory hashes = new bytes32[](n);
            for (uint32 i; i < n; ++i) {
                uint32 index = 8 * (base + i) + 7;
                indices[i] = index;
                d.voters[base + i] = index;
                raw[2263] = bytes1(uint8(index));
                hashes[i] = keccak256(raw);
                d.hashes[base + i] = hashes[i];
                if (base == start) {
                    d.payload[2266 * i] = bytes1(uint8(index >> 8));
                    d.payload[2266 * i + 1] = bytes1(uint8(index));
                    d.payload[2266 * i + 2265] = raw[2263];
                }
            }
            d.pages[page] = keccak256(abi.encode(indices, hashes));
        }
    }

    function testFullAndPartial() external view {
        this.checkPage(_make(124, 0));
        this.checkPage(_make(125, 96));
        this.checkPage(_make(249, 224));
        this.checkPage(_make(511, 480));
        this.checkPage(_make(512, 480));
    }

    function _reject(Input memory d) private view {
        try this.checkPage(d) {
            revert("unexpected page");
        } catch (bytes memory err) {
            require(bytes4(err) == Slices.WrongSlice.selector);
        }
    }

    function testImmediateRefusals() external view {
        Input memory d = _make(125, 32);
        d.start = 64;
        _reject(d);
        d.start = 31;
        _reject(d);
        d.start = 32;
        d.pages[3] ^= bytes32(uint256(1));
        _reject(d);
        d.pages[3] ^= bytes32(uint256(1));
        d.payload[1] ^= 0x01;
        _reject(d);
        d.payload[1] ^= 0x01;
        d.payload[2265] ^= 0x01;
        _reject(d);
        d = _make(124, 96);
        d.payload = bytes.concat(d.payload, hex"00");
        _reject(d);
        d.payload = new bytes(2266 * 27);
        _reject(d);
    }
}
