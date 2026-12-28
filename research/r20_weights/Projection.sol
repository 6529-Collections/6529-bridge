// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IR20Roots} from "./IR20Roots.sol";

/// Cost fixture only. These old signed histories contain no Rule 20 record.
/// Literal projections reproduce the independently computed digests for a
/// closed set of archives and have no authority outside this comparison.
contract Projection is IR20Roots {
    uint32 public immutable size;
    bytes32 public immutable bootstrap;

    constructor(uint32 count) {
        require(block.chainid == 31337);
        size = count;
        if (count == 1000) bootstrap = 0x0cb944fba0872c37606bf5ab8772594ed535cc6c124f0f2f5c44b12804ba801c;
        else if (count == 2000) bootstrap = 0x361f3f2c0384ec83b67976c4b9536c88de00cb02bd14c02d052505960e80d51f;
        else if (count == 4096) bootstrap = 0x7c440ff242a8127bd7a8dfe96693c3a0bb23f1a4708da769eb0d14aef1bebb1b;
        else revert();
    }

    function table(uint32 day) external view returns (bytes32 k, bytes32 v, uint32, uint64 w, uint64, uint64) {
        require(day == 20746 || day == 20747);
        bool prior = day == 20746;
        if (size == 1000) {
            k = 0x852fe4ce265f41873d8efa940f694e8368010f1018d6fbd7e9c7e2bbaaccb306;
            v = prior
                ? bytes32(0x12283d730de0799fe32f862769ccdc5e29dace74f359fcf37455e2aad2477194)
                : bytes32(0x6019998d6916549c424c95766d2cef454eb822c04d57e438a9b298a8bef241a6);
            w = prior ? 266250000 : 254872500;
        } else if (size == 2000) {
            k = 0x432bf29816d7d6855ba47ff3e636bdef20f9b5d2654962b5f4b2d882c1d05566;
            v = prior
                ? bytes32(0x34579190d0f5a90bf4c95a7a8e4dca0efbf50588939f94b7cd43201284b50fcc)
                : bytes32(0x4cc5338a2f1948ee60c9b7fc8a636f16dffbddefd2878a481838ae2e33009284);
            w = prior ? 1032500000 : 980745000;
        } else {
            k = 0x89cda3cca748d33279b3d86839afd6eb18cf1ab26cb0870122aa624ade6d18b4;
            v = prior
                ? bytes32(0x65f751b33210f12b5e4f15a6efe8a77134f6a6487031f67b5c10e6f7ad23ddec)
                : bytes32(0xe900ee4a57053d31cf41ce0ba71d3709b84aa30dbc561e2b8e220af8cc8639ec);
            w = prior ? 4260864000 : 4030384128;
        }
        return (k, v, size, w, w, 0);
    }
}
