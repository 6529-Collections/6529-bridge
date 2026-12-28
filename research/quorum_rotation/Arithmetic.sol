// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeFfg} from "../../test/r19/native/NativeFfg.sol";
import {RotationRoster} from "../../test/r19/shs/RotationRoster.sol";

interface WeightProof {
    function verify(bytes calldata proof, uint256[] calldata publicValues) external view returns (bool);
}

/// A cached fact is only arithmetic. The direct verifier authenticates every
/// input again at consumption. Identical arithmetic may serve different links.
abstract contract Arithmetic {
    error WrongProgram();
    error WrongProof();
    error AlreadyProven();
    error MissingProof();

    struct Ballots {
        uint32 prior;
        uint32 seen;
        uint32 timely;
        uint64 previousWeight;
        uint64 currentWeight;
        uint64 timelyWeight;
    }

    bytes32 public constant PROGRAM = 0x7a6680374afe150b5b2ef9bb2916b1bfaa9e298ef29846d3169de50b8c3df320;
    WeightProof public immutable verifier;
    mapping(bytes32 => bool) public proven;

    event Proven(bytes32 indexed statement, bytes32 indexed proofDigest);

    constructor(WeightProof v) {
        if (block.chainid != 31337 || address(v).codehash != PROGRAM) revert WrongProgram();
        verifier = v;
    }

    /// Anyone can pay for a valid proof. It cannot select a branch or list.
    function prove(bytes calldata proof, uint256[] calldata words) external {
        if (
            block.chainid != 31337 || address(verifier).codehash != PROGRAM || words.length != 17
                || msg.data.length > 131072
        ) revert WrongProof();
        for (uint256 i; i < 17; ++i) {
            if (words[i] > type(uint32).max) revert WrongProof();
        }
        // This trace permits only a trailing unoccupied seat. A bit in
        // that position cannot count as native participation.
        uint256 n = words[5] == 0 ? 5 : 6;
        if ((words[9] | words[10] | words[11] | words[12]) >> n != 0) revert WrongProof();
        bytes32 statement = keccak256(abi.encode(words));
        if (proven[statement]) revert AlreadyProven();
        try verifier.verify(proof, words) returns (bool valid) {
            if (!valid) revert WrongProof();
        } catch {
            revert WrongProof();
        }
        proven[statement] = true;
        emit Proven(statement, keccak256(proof));
    }

    function _requireProof(RotationRoster lists, bytes32 roster, Ballots memory b, uint32 late, uint64 combined)
        internal
        view
    {
        uint256 n = lists.ids(roster).length;
        if (n != 5 && n != 6) revert WrongProof();
        if ((b.prior | b.seen | b.timely | late) >> n != 0) revert WrongProof();
        uint256[] memory words = new uint256[](17);
        for (uint32 i; i < n; ++i) {
            words[i] = lists.activeWeight(roster, i);
            if (words[i] == 0) revert WrongProof();
        }
        NativeFfg.Weights memory totals = lists.weights(roster);
        if (!totals.present) revert WrongProof();
        words[6] = totals.w;
        words[7] = totals.x;
        words[8] = totals.f;
        words[9] = b.prior;
        words[10] = b.seen;
        words[11] = b.timely;
        words[12] = late;
        words[13] = b.previousWeight;
        words[14] = b.currentWeight;
        words[15] = b.timelyWeight;
        words[16] = combined;
        if (!proven[keccak256(abi.encode(words))]) revert MissingProof();
    }
}
