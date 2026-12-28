// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ITrialXmss, TrialXmss} from "./SynchronizedStanding.sol";

/// Local rehearsal with six pinned devnet observations. The fixture supplies
/// the daily roots, electorate, weights and initial key bindings. Verifying
/// the extra signatures does not establish native or Ethereum finality.
contract DailySynchronized {
    error WrongAnchor();
    error WrongKeys();
    error WrongDay();
    error WrongRenewal();
    error WrongShares();
    error InsufficientWeight();
    error WrongDuty();
    error InvalidShare();

    uint64 private constant FIRST = 20745;
    uint64 private constant CHANGE = FIRST + 3;
    uint256 private constant SIZE = 2264;
    bytes32 private constant DAY = keccak256("6529.Local.Daily.leanXMSS.160.v1");
    bytes32 private constant RENEW = keccak256("6529.Local.Renew.leanXMSS.160.v1");

    struct Day {
        uint64 day;
        bytes32 cycle;
        bytes32 roster;
        bytes32 basis;
        bytes32 walletRoot;
        bytes32 cutoffHash;
        uint64 boundary;
        uint64 cutoff;
        uint64 totalTdh;
        uint64 totalWeight;
        uint64[6] weights;
    }

    ITrialXmss public immutable verifier;
    bytes32 public immutable network;
    bytes32[6] private seats;
    bytes32[6] private expected;
    bytes[6] private keys;
    bytes32 public keyPin;
    bytes32 public latest;
    uint64 public nextDay = FIRST;
    bool public renewed;

    event Accepted(uint64 indexed day, bytes32 indexed dayHash, uint8 mask, uint256 signedWeight, uint64 totalWeight);
    event Renewed(uint64 indexed firstDay, bytes32 indexed previousPin, bytes32 indexed nextPin);

    constructor(
        bytes32 pin,
        bytes32 source,
        bytes32[6] memory ids,
        bytes[6] memory initial,
        bytes32[6] memory dayHashes,
        bytes memory creation
    ) {
        if (source == 0 || keccak256(abi.encode(source, ids, initial, dayHashes)) != pin) {
            revert WrongAnchor();
        }
        bytes32 last;
        for (uint256 i; i < 6; ++i) {
            if (ids[i] <= last || dayHashes[i] == 0) revert WrongAnchor();
            last = ids[i];
        }
        network = source;
        seats = ids;
        expected = dayHashes;
        verifier = TrialXmss.deploy(creation);
        _checkKeys(initial, false);
        _install(keccak256(abi.encode(source, ids, FIRST, initial)), initial);
    }

    /// Every day has its own denominator, including seats absent from the submission.
    function submit(Day calldata d, uint8 mask, bytes calldata shares) external {
        TrialXmss.check(verifier);
        if (d.day != nextDay || d.day >= CHANGE + 3) revert WrongDay();
        if (d.day >= CHANGE && !renewed) revert WrongRenewal();
        bytes32 h = keccak256(abi.encode(d));
        if (
            h != expected[d.day - FIRST] || d.cycle == 0 || d.roster == 0 || d.basis == 0 || d.walletRoot == 0
                || d.cutoffHash == 0 || d.boundary != d.day * 1 days || d.cutoff == 0 || d.totalTdh == 0
        ) revert WrongDay();
        if (mask >= 64) revert WrongShares();

        uint256 total;
        uint256 signed;
        for (uint256 i; i < 6; ++i) {
            if (d.weights[i] == 0) revert WrongDay();
            total += d.weights[i];
            if (((mask >> i) & 1) != 0) signed += d.weights[i];
        }
        if (total != d.totalWeight) revert WrongDay();
        if (signed * 3 <= total * 2) revert InsufficientWeight();

        uint64 leaf = d.day - (renewed ? CHANGE : FIRST);
        _verify(leaf, _message(DAY, d.day, h), mask, shares);
        latest = h;
        nextDay = d.day + 1;
        emit Accepted(d.day, h, mask, signed, d.totalWeight);
    }

    /// Each old key uses its last leaf solely to authorize its successor set.
    /// Missing renewal stalls the next day. No relayer can override it.
    function renew(bytes[6] calldata successors, bytes calldata shares) external {
        TrialXmss.check(verifier);
        if (renewed || nextDay != CHANGE) revert WrongRenewal();
        _checkKeys(successors, true);
        bytes32 pin = keccak256(abi.encode(network, seats, CHANGE, successors));
        _verify(3, _message(RENEW, CHANGE - 1, pin), 63, shares);
        emit Renewed(CHANGE, keyPin, pin);
        _install(pin, successors);
        renewed = true;
    }

    function _message(bytes32 domain, uint64 day, bytes32 target) private view returns (bytes memory) {
        bytes32 digest = keccak256(abi.encode(domain, block.chainid, address(this), network, keyPin, latest, target));
        return abi.encodePacked(day, digest);
    }

    function _verify(uint64 leaf, bytes memory message, uint8 mask, bytes calldata shares) private view {
        uint256 count;
        for (uint256 i; i < 6; ++i) {
            count += (mask >> i) & 1;
        }
        if (shares.length != count * SIZE) revert WrongShares();
        uint256 offset;
        for (uint256 i; i < 6; ++i) {
            if (((mask >> i) & 1) == 0) continue;
            bytes calldata sig = shares[offset:offset + SIZE];
            if (uint32(bytes4(sig[:4])) != leaf) revert WrongDuty();
            if (!verifier.verify(keys[i], message, sig)) revert InvalidShare();
            offset += SIZE;
        }
    }

    function _checkKeys(bytes[6] memory candidates, bool rotation) private view {
        for (uint256 i; i < 6; ++i) {
            bytes32 h = keccak256(candidates[i]);
            if (candidates[i].length != 40 || h == keccak256(new bytes(40))) revert WrongKeys();
            for (uint256 j; j < i; ++j) {
                if (h == keccak256(candidates[j])) revert WrongKeys();
            }
            if (rotation) {
                for (uint256 j; j < 6; ++j) {
                    if (h == keccak256(keys[j])) revert WrongKeys();
                }
            }
        }
    }

    function _install(bytes32 pin, bytes[6] memory candidates) private {
        for (uint256 i; i < 6; ++i) {
            keys[i] = candidates[i];
        }
        keyPin = pin;
    }
}
