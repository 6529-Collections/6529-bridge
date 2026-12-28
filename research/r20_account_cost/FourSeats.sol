// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IPairRoots} from "./AccountBinding.sol";
import {IR20Roots} from "../r20_weights/IR20Roots.sol";
import {IOldWindow} from "../r20_weights/R20LegacyWeights.sol";
import {R20Page} from "../r20_weights/R20Weights.sol";

// Projection of examples()["changed-account"]. Only the ID and account offsets
// are read in this unit test. The replay uses the authentic full point pages.
contract FourSeats is IOldWindow, IPairRoots {
    bytes32 constant OLD = 0x9b9a5a59d087d7da138522f0062302695f29ba665ab1020ac42ce0a5fb97430c;
    bytes32 constant MOVED = 0x5fd4200dc72964d4b3de1667487fbfa7e2fcdf53540e9dfad1659c4faf238a54;
    bytes32 constant STABLE = 0xc4b61509d65c201ed7b2387611d33f94712da0e20ec5647517539a09b6ffdfd7;
    bool immutable changed;
    bool immutable version2;
    bytes32 public constant override(IOldWindow, IR20Roots) bootstrap = bytes32(uint256(1));

    constructor(bool moved, bool usePairs, bool swap) {
        changed = moved;
        version2 = usePairs;
        bytes32 first = 0x269b86b2e2ce60493186b6fb5596e4863bbc53ff8c46c60efb7ce196ced046a1;
        bytes32 second = 0x6dd6eaafcc4b9fa2a5d7cce4d331c163834d37e47572649d33bdeeb5c680f131;
        bytes memory payload = abi.encodePacked(
            hex"00",
            row(swap ? second : first, 0x0000000000000000000000000c5951d10300b42c6a2fe1c82282982bbbdba761, 11),
            row(swap ? first : second, 0x0000000000000000000000002c0afff30dd0dd84dc80c0e42f9e5c552fa0749d, 22),
            row(
                0xac13a74505cb5654a7a432a3a8e589560a7cda8a982b9bfdc3080944460e95cf,
                0x000000000000000000000000fa217f52e239aa442eba04fb99aebc22bd5271e5,
                33
            ),
            row(
                0xb86f23c83f5d179a4fe40221d85fe16b2d1ddbf14e153d056efd7d49c0530b45,
                0x00000000000000000000000001867b1432e84ebd30039dd5e95a7979ba143cf0,
                44
            )
        );
        new R20Page(payload);
    }

    function row(bytes32 key, bytes32 account, uint64 weight) private pure returns (bytes memory) {
        return abi.encodePacked(key, weight, hex"01", account, new bytes(96));
    }

    function book() external view returns (address) {
        return address(this);
    }

    function roster(uint32 day) external pure returns (bytes32, uint256, uint64, uint64, uint64) {
        require(day == 20746);
        return (OLD, 4, 110, 110, 0);
    }

    function schema() external view returns (uint16) {
        return version2 ? 2 : 1;
    }

    function roots() external view returns (bytes32, bytes32) {
        return (OLD, changed ? MOVED : STABLE);
    }

    function authorized(uint32 day) external view returns (bytes32) {
        require(day == 20746 || day == 20747);
        return day == 20746 ? OLD : (changed ? MOVED : STABLE);
    }

    function table(uint32 day) external view returns (bytes32, bytes32, uint32, uint64, uint64, uint64) {
        require(day == 20746 || day == 20747);
        bytes32 digest = 0xd8d68627d07684cafbecaf9d4c76199fd0662fd06d9f5563ea97f0c91bfeb91a;
        if (version2) {
            digest = 0xc882558bd85860dfe6980e0f5f9bfcb28d1244797b9688b73aff71d690f83de3;
            if (changed && day == 20747) digest = 0x184623a5309b419d42bfc106959b2e28a41470d9814288b374068a4e387c0281;
        }
        return (digest, 0x5c4538c29b3f05edeb57d1e5e84e7969d25a48a0c01cb602f1dc83761b6b3e2f, 4, 110, 110, 0);
    }
}
