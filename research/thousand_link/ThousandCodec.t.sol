// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {ThousandCodec as Codec} from "./ThousandCodec.sol";

/// Commitment-only vectors. The bytes are arbitrary test strings, never
/// passed to a signature verifier or used to authorize any state.
contract ThousandCodecTest {
    function makeFrame(uint64 slot) private pure returns (Codec.Frame memory f) {
        uint32 n = slot == 312 ? 124 : 125;
        f.state.networkId = bytes32(uint256(9));
        f.state.ruleVersion = 2;
        f.state.height = slot;
        f.state.nativeTime = 20746 * 86400000 + slot * 300000;
        f.state.epoch = 39;
        f.state.rosterRoot = bytes32(uint256(6));
        f.proposer = 123;
        f.opening = bytes32(uint256(8));
        f.randao = new bytes(2264);
        f.voters = new uint32[](n);
        f.hashes = new bytes32[](n);
        bytes memory padding = new bytes(2260);
        for (uint32 i; i < n; ++i) {
            f.voters[i] = 999 - (n - 1 - i) * 8;
            f.hashes[i] = keccak256(abi.encodePacked(f.voters[i], padding));
        }
    }

    function roots(Codec.Frame calldata f) external pure returns (bytes32, bytes32) {
        Wire.Context memory c;
        c.parent = bytes32(uint256(1));
        c.proposerId = bytes32(uint256(2));
        c.mix = bytes32(uint256(3));
        c.source.epoch = 37;
        c.source.root = bytes32(uint256(4));
        c.target = bytes32(uint256(5));
        c.manifest = bytes32(uint256(7));
        return (Codec.body(f, c), Codec.root(f, c));
    }

    /// Cross-checked with the independent CE body encoder and a full
    /// ordered list of 2,264-byte test payloads, including seat 999.
    function testDenseRootsAndSidecarOrder() external view {
        Codec.Frame memory f = makeFrame(312);
        (bytes32 b, bytes32 h) = this.roots(f);
        require(b == 0x6cb5cebf3e10d736b40df8786ef7623c1d42fce1bb91cb1c3c9f0c14cb3d58b5);
        require(h == 0x01ccae1cd06b2deb3fbe35831e710979344ea6de2b6ae390e9d7d05e22f33602);
        f = makeFrame(313);
        (b, h) = this.roots(f);
        require(b == 0xd312d085aeac94b2e348d2f55117f71946c7eecdce0172e37321a2ebfb53b556);
        require(h == 0x87f8d40455400caef4544ce3e4ab5d8f01f26b6ee232f86b83a62a44f9a6eca2);
        (f.hashes[41], f.hashes[42]) = (f.hashes[42], f.hashes[41]);
        (bytes32 changedBody, bytes32 changedHead) = this.roots(f);
        require(changedBody == b && changedHead != h);
    }

    function _reject(Codec.Frame memory f) private view {
        try this.roots(f) {
            revert("invalid group accepted");
        } catch (bytes memory err) {
            require(bytes4(err) == Codec.WrongShape.selector);
        }
    }

    function testOrderedDistinctIndicesAndWidth() external view {
        Codec.Frame memory f = makeFrame(313);
        f.voters[42] = f.voters[41];
        _reject(f);
        f.voters[42] = f.voters[41] - 1;
        _reject(f);
        f.voters[42] = f.voters[41] + 8;
        f.voters[124] = 1000;
        _reject(f);
        f.voters[124] = 999;
        f.hashes = new bytes32[](124);
        _reject(f);
        f = makeFrame(312);
        f.state.height = 313;
        _reject(f);
    }
}
