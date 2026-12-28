// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {DailySynchronized} from "./DailySynchronized.sol";
import {ITrialXmss, TrialXmss} from "./SynchronizedStanding.sol";

/// Two eight-day terms on a fixed local history. Independent Validator
/// checks supply the daily tuples, voting weights and native starting parent.
/// A separate test anchor supplies the initial key enrollment. The extra
/// signatures authorize no action and establish no native or Ethereum finality.
contract DailyLane {
    error WrongAnchor();
    error WrongDay();
    error WrongKeys();
    error RetiredKey();
    error WrongRotation();
    error WrongWeights();
    error WrongShares();
    error InsufficientWeight();
    error WrongLeaf();
    error InvalidShare();

    uint64 private constant FIRST = 20746;
    uint64 private constant TERM = 8;
    uint64 private constant SIZE = 2264;
    bytes32 private constant ENROLL = keccak256("6529.Lab.DailyEnrollment.v1");
    bytes32 private constant ROSTER = keccak256("6529.Lab.DailyRoster.v1");
    bytes32 private constant DUTY = keccak256("6529.Lab.DailyAttestation.v1");
    bytes32 private constant OBJECT = keccak256("6529.Lab.DailyObject.v1");
    bytes32 private constant RECORD = keccak256("6529.Lab.DailyRecord.v1");

    ITrialXmss public immutable verifier;
    bytes32 public immutable network;
    bytes32[6] private seats;
    bytes32[16] private expected;
    bytes32 public parent;
    bytes32 public previous;
    bytes32 public term;
    uint64 public nextDay = FIRST;
    mapping(bytes32 keyHash => bool) public retired;
    mapping(uint64 day => bytes32 digest) public recordHash;

    event Accepted(uint64 indexed day, bytes32 indexed checkpoint, bytes32 indexed statement, bytes record);
    event TermEnded(uint64 indexed day, bytes32 indexed enrollment, bytes32 indexed following);

    constructor(
        bytes32 pin,
        bytes32 source,
        bytes32 startingParent,
        bytes32[6] memory ids,
        bytes32 initialEnrollment,
        bytes32[16] memory dayHashes,
        bytes memory creation
    ) {
        if (
            source == 0 || startingParent == 0 || initialEnrollment == 0
                || keccak256(abi.encode(source, startingParent, ids, initialEnrollment, dayHashes)) != pin
        ) revert WrongAnchor();
        bytes32 last;
        for (uint256 i; i < 6; ++i) {
            if (ids[i] <= last) revert WrongAnchor();
            last = ids[i];
        }
        for (uint256 i; i < 16; ++i) {
            if (dayHashes[i] == 0) revert WrongAnchor();
        }
        network = source;
        parent = startingParent;
        seats = ids;
        term = initialEnrollment;
        expected = dayHashes;
        verifier = TrialXmss.deploy(creation);
    }

    /// Only day eight can commit a successor. The first day of its term
    /// must open the exact signed commitment using six fresh keys.
    function submit(
        DailySynchronized.Day calldata d,
        bytes[6] calldata keys,
        bytes32 following,
        uint8 bitmap,
        bytes calldata shares
    ) external returns (bytes memory record) {
        TrialXmss.check(verifier);
        bytes32 nativeHash = keccak256(abi.encode(d));
        if (
            d.day != nextDay || d.day >= FIRST + 2 * TERM || nativeHash != expected[d.day - FIRST] || d.basis != parent
                || d.cycle == 0 || d.roster == 0 || d.walletRoot == 0 || d.cutoffHash == 0
                || d.boundary != d.day * 1 days || d.cutoff == 0 || d.totalTdh == 0
        ) revert WrongDay();
        if ((d.day == FIRST + TERM - 1) != (following != 0)) revert WrongRotation();

        uint64 leaf = (d.day - FIRST) % TERM;
        bytes32[6] memory fingerprints = _open(d.day - leaf, keys);
        (uint64 signed, uint64 width) = _tally(d, bitmap);
        if (shares.length != width) revert WrongShares();
        // Packed arrays pad each element to a word. These weights are eight bytes each.
        uint64[6] calldata w = d.weights;
        bytes32 roster = keccak256(abi.encodePacked(ROSTER, term, d.roster, w[0], w[1], w[2], w[3], w[4], w[5]));
        bytes32 statement =
            keccak256(abi.encodePacked(DUTY, network, d.day, leaf, previous, roster, following, nativeHash));
        bytes memory payload = abi.encodePacked(d.day, statement);
        _verify(keys, leaf, payload, bitmap, shares);

        bytes32 objectHash = keccak256(abi.encodePacked(OBJECT, payload, following, bitmap, shares));
        uint64 length = 32 + 40 + 32 + 1 + width;
        record = abi.encodePacked(
            RECORD, d.day, d.cycle, roster, statement, signed, d.totalWeight, bitmap, length, objectHash
        );
        recordHash[d.day] = keccak256(record);
        parent = d.cycle;
        previous = statement;
        nextDay = d.day + 1;
        if (leaf == TERM - 1) {
            for (uint256 i; i < 6; ++i) {
                retired[fingerprints[i]] = true;
            }
            emit TermEnded(d.day, term, following);
            term = following;
        }
        emit Accepted(d.day, d.cycle, statement, record);
    }

    function _open(uint64 first, bytes[6] calldata keys) private view returns (bytes32[6] memory hashes) {
        bytes memory rows = abi.encodePacked(ENROLL, network, first, TERM);
        for (uint256 i; i < 6; ++i) {
            if (keys[i].length != 40) revert WrongKeys();
            bytes32 h = keccak256(keys[i]);
            if (h == keccak256(new bytes(40))) revert WrongKeys();
            if (retired[h]) revert RetiredKey();
            for (uint256 j; j < i; ++j) {
                if (hashes[j] == h) revert WrongKeys();
            }
            hashes[i] = h;
            rows = bytes.concat(rows, seats[i], h);
        }
        if (keccak256(rows) != term) revert WrongKeys();
    }

    function _tally(DailySynchronized.Day calldata d, uint8 bitmap) private pure returns (uint64 signed, uint64 width) {
        if (bitmap == 0 || bitmap >= 64) revert WrongShares();
        uint64 total;
        for (uint256 i; i < 6; ++i) {
            uint64 weight = d.weights[i];
            if (weight == 0 || weight > d.totalWeight - total) revert WrongWeights();
            total += weight;
            if (((bitmap >> i) & 1) != 0) {
                signed += weight;
                width += SIZE;
            }
        }
        if (total != d.totalWeight) revert WrongWeights();
        if (uint256(signed) * 3 <= uint256(total) * 2) revert InsufficientWeight();
    }

    function _verify(bytes[6] calldata keys, uint64 leaf, bytes memory payload, uint8 bitmap, bytes calldata shares)
        private
        view
    {
        uint256 offset;
        for (uint256 i; i < 6; ++i) {
            if (((bitmap >> i) & 1) == 0) continue;
            bytes calldata share = shares[offset:offset + SIZE];
            if (uint32(bytes4(share[:4])) != leaf) revert WrongLeaf();
            if (!verifier.verify(keys[i], payload, share)) revert InvalidShare();
            offset += SIZE;
        }
    }
}
