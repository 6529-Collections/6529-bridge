// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ValidatorWindow} from "./ValidatorWindow.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {Outbox} from "../../../src/Outbox.sol";
import {DailyProof} from "./DailyWallet.sol";

/// Only the test network's latest accepted sample, with no wall-clock freshness claim.
/// The general Rule 19 readers continue to reject the earlier profiles.
contract WindowReader {
    error NoSample();
    error WrongDay();
    error WrongAccount();
    error NotRated();

    bytes32 private constant LEAF = keccak256("6529.TdhWalletLeaf.v1");
    bytes32 private constant LIST = keccak256("6529.TdhWalletRoot.v1");
    ValidatorWindow public immutable feed;

    constructor(ValidatorWindow source) {
        if (block.chainid != 31337 || address(source).code.length == 0) revert NoSample();
        feed = source;
    }

    function _block() private view returns (bytes32) {
        if (block.chainid != 31337 || feed.next() == 0) revert NoSample();
        return feed.latest();
    }

    /// Return the verified wallet's TDH for the applied day. Separately
    /// report the enrolled validator's weight and the day that produced it.
    function walletAtLatest(address wallet, bytes[3] calldata values, DailyProof.Opening calldata opening)
        external
        view
        returns (uint32 cycle, uint64 walletTdh, uint64 identityTdh, uint32 weightDay, uint64 votingWeight)
    {
        bytes32 root = _block();
        bytes calldata meta = StateProof.verify(root, hex"0001", values[0]);
        if (meta.length != 8 || bytes4(meta[:4]) != 0x00010001) revert WrongDay();
        cycle = uint32(bytes4(meta[4:]));
        if (cycle == 0) revert WrongDay();
        bytes calldata d = StateProof.verify(root, abi.encodePacked(hex"0d03", cycle), values[1]);
        if (d.length != 284 || bytes4(d[:4]) != 0x0d030001 || uint64(bytes8(d[4:12])) != uint64(cycle) * 1 days) {
            revert WrongDay();
        }
        uint32 count = uint32(bytes4(d[124:128]));
        bytes32 leaf = keccak256(abi.encode(LEAF, wallet, opening.standing));
        if (
            opening.standing.walletCount != 1 || opening.index >= count
                || Outbox.openClass(LIST, leaf, opening.index, count, opening.siblings) != bytes32(d[92:124])
        ) revert WrongAccount();
        bytes calldata v = StateProof.verify(root, abi.encodePacked(hex"0c12", bytes12(0), wallet), values[2]);
        if (v.length != 102 || bytes4(v[:4]) != 0x0c120001 || address(bytes20(v[16:36])) != wallet) {
            revert WrongAccount();
        }
        walletTdh = opening.standing.walletTDH;
        identityTdh = opening.standing.identityTDH;
        weightDay = uint32(bytes4(v[82:86]));
        votingWeight = uint64(bytes8(v[74:82]));
    }

    /// Narrow test of an active imported principal under rules 6 and 7.
    function nicAtLatest(address wallet, bytes[3] calldata values)
        external
        view
        returns (bytes32 principal, int128 nic, uint64 raters)
    {
        bytes32 root = _block();
        if (feed.rule() < 6 || feed.rule() > 7) revert WrongAccount();
        bytes calldata binding = StateProof.verify(root, abi.encodePacked(hex"0102", wallet), values[0]);
        if (binding.length != 74 || bytes4(binding[:4]) != 0x01020001) revert WrongAccount();
        principal = bytes32(binding[4:36]);
        bytes calldata identity = StateProof.verify(root, abi.encodePacked(hex"0101", principal), values[1]);
        if (identity.length < 60 || bytes4(identity[:4]) != 0x01010001 || uint8(identity[5]) != 1) {
            revert WrongAccount();
        }
        bytes calldata total =
            StateProof.verify(root, abi.encodePacked(hex"070401", principal, uint8(2), bytes32(0)), values[2]);
        if (total.length != 28 || bytes4(total[:4]) != 0x07040001) revert NotRated();
        nic = int128(uint128(bytes16(total[4:20])));
        raters = uint64(bytes8(total[20:28]));
    }
}
