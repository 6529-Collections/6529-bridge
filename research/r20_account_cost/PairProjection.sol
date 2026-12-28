// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Projection} from "../r20_weights/Projection.sol";
import {IPairRoots} from "./AccountBinding.sol";

/// A fixed projection of the three closed archives, solely for costing.
/// No signed history here actually contains a version-two 0c29 record.
contract PairProjection is IPairRoots {
    Projection private immutable fixture;
    bytes32 public immutable bootstrap;
    bytes32 private immutable pairs;
    bytes32 private immutable previous;
    bytes32 private immutable current;

    constructor(Projection baseline) {
        fixture = baseline;
        bootstrap = baseline.bootstrap();
        uint32 count = baseline.size();
        if (count == 1000) {
            pairs = 0x55f8107db83371b0c9b79c93456072e4e62692be163cd7e14f7176b7b9d40f24;
            previous = 0xb4d2db808a7645e011c0eebf2ff7766876b3ebda759012973ba44963f8fbf21d;
            current = 0x558a6da114db3717884fa4cbab2df49a42ee230ff19faeb5e02a4e2a42a8eedd;
        } else if (count == 2000) {
            pairs = 0x728755a8a099b1386c56863275b794607082784d8dc8429c061058de26679bae;
            previous = 0xf716ecb6ed5b84848500fc856523810c1905e14afca8f347d575683d4642e289;
            current = 0x5b01895ab8f9c57847acef63e93b331ad8760f1e11c18fc3090aea4fdcb08718;
        } else if (count == 4096) {
            pairs = 0x88f48361488a5936cd216d192367477376518d7cddd3c221773e0ab87969a510;
            previous = 0x7c29a058809408dae08379da385bdb8a3a3181f39b3a145cd6ce30ab4fcf8a7b;
            current = 0xc3bf5032a1f13a22de79a9935699f6f3297d4bb9467c6a11e08f3aa0b6a8fd06;
        } else {
            revert();
        }
    }

    function schema() external pure returns (uint16) {
        return 2;
    }

    function roots() external view returns (bytes32, bytes32) {
        return (previous, current);
    }

    function table(uint32 day) external view returns (bytes32, bytes32 h, uint32 n, uint64 w, uint64 x, uint64 f) {
        (, h, n, w, x, f) = fixture.table(day);
        return (pairs, h, n, w, x, f);
    }
}
