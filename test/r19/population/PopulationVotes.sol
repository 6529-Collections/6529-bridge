// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointBls} from "../CheckpointBls.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {Population} from "./Population.sol";

/// @notice Local Rule 1 rehearsal for one native target and its late votes.
/// @dev The test driver authenticates the daily metadata and committee order
/// against the native fixture. It supplies a synthetic source, target and
/// ordered inclusion log. This contract cannot derive any of those alone.
contract PopulationVotes {
    error BadStart();
    error BadOrder();
    error BadVote();
    error BadCommittee();
    error BadKey();

    uint64 private constant FIRST = 3208;
    uint64 private constant EPOCH = 401;
    uint256 private constant MEMBER = 75;
    uint256 private constant KEY = 144;

    struct Setup {
        bytes32 network;
        bytes32 root;
        Population.Header header;
        bytes32 source;
        bytes32 target;
        bytes32[8] committees;
        bytes32 log;
    }

    struct Evidence {
        uint64 included;
        bytes wire;
        bytes members;
        bytes points;
        bytes affine;
        bytes32 next;
    }

    struct Report {
        bytes32 digest;
        uint64 added;
        uint64 current;
        uint64 previous;
        uint32 first;
        uint32 credited;
    }

    bytes32 public immutable network;
    bytes32 public immutable root;
    bytes32 public immutable source;
    bytes32 public immutable target;
    uint32 public immutable size;
    uint32 private immutable groups;
    Ffg.Weights private weights;
    bytes32[8] private committees;

    bytes32 public remaining;
    uint256[16] public seen;
    uint64 public last;
    uint64 public timely;
    uint64 public total;

    event Included(uint64 indexed atSlot, bytes32 indexed digest, uint64 added, uint32 first, uint32 credited);

    constructor(Setup memory s) {
        Population.Header memory h = s.header;
        if (
            block.chainid != 31337 || s.network == 0 || s.log == 0 || s.source == 0 || s.target == 0 || h.day != 20747
                || h.keys == 0 || h.keys > 4096 || h.w == 0 || uint256(h.x) + h.f > h.w
                || keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"), h)) != s.root
        ) revert BadStart();
        network = s.network;
        root = s.root;
        source = s.source;
        target = s.target;
        size = h.keys;
        groups = (h.keys + 1599) / 1600;
        weights = Ffg.Weights(h.w, h.x, h.f, true);
        committees = s.committees;
        remaining = s.log;
    }

    /// The native strict predicate on this roster. A positive answer is
    /// about sufficient target weight, never a finalized checkpoint.
    function sufficient(uint64 weight) external view returns (bool) {
        return Ffg.justified(weight, weights);
    }

    /// Only the rehearsal's full-coverage VoteItems, one per block, fit.
    /// An absent singleton committee has no item. It cannot be covered by
    /// an all-zero count vector. Bigger rosters may cover multiple committees.
    function _layout(Evidence calldata proof) private view returns (uint256 n) {
        bytes calldata v = proof.wire;
        if (v.length < 256 || proof.affine.length != 192) revert BadVote();
        uint64 slot = uint64(bytes8(v[:8]));
        if (
            slot < FIRST || slot >= FIRST + 8 || slot >= proof.included || proof.included >= FIRST + 16
                || uint64(bytes8(v[40:])) >= EPOCH || uint64(bytes8(v[80:])) != EPOCH || bytes32(v[120:]) != root
        ) revert BadVote();
        uint256 j = slot - FIRST;
        n = uint256(size) * (j + 1) / 8 - uint256(size) * j / 8;
        if (
            v.length != 254 + 2 * n || uint32(bytes4(v[154:])) != n
                || uint16(bytes2(v[152:])) != (uint256(1) << groups) - 1 || proof.members.length != MEMBER * n
                || proof.points.length != KEY * n || keccak256(proof.members) != committees[j]
        ) revert BadCommittee();
        uint256 start = j * groups;
        uint256 slices = 8 * groups;
        uint256 offset = size * start / slices;
        uint256 i;
        for (uint256 c = 1; c <= groups; ++c) {
            uint256 end = size * (start + c) / slices - offset;
            bool nonempty;
            for (; i < end; ++i) {
                if (uint16(bytes2(v[158 + 2 * i:])) != 0) nonempty = true;
            }
            if (!nonempty) revert BadCommittee();
        }
    }

    /// Validate a compressed public key against its key ID and its affine
    /// coordinates using the same verifier as the small native replay.
    function _key(bytes calldata points, uint256 i, bytes32 id) private view returns (bytes memory) {
        uint256 p = i * KEY;
        bytes calldata compressed = points[p:p + 48];
        if (keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(compressed))) != id) revert BadKey();
        return CheckpointBls.key(compressed, points[p + 48:p + KEY]);
    }

    /// The scalar enters the native aggregate in full. Only the first
    /// inclusion of the key can add weight, even for a count above one.
    function _verify(Evidence calldata proof, uint256 n, Report memory r) private {
        bytes calldata v = proof.wire;
        bytes calldata rows = proof.members;
        uint64 sourceEpoch = uint64(bytes8(v[40:]));
        bytes32 sourceRoot = bytes32(v[48:]);
        bytes32 targetRoot = bytes32(v[88:]);
        r.digest = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"),
                network,
                uint64(bytes8(v[:8])),
                bytes32(v[8:]),
                sourceEpoch,
                sourceRoot,
                EPOCH,
                targetRoot,
                root
            )
        );
        // The source at the duty is also the previous justified source
        // at the next epoch under this fixture's authenticated starting state.
        bool matches = sourceEpoch == EPOCH - 1 && sourceRoot == source && targetRoot == target;
        uint256[16] memory bits = seen;
        bytes memory signers = new bytes(n * 160);
        uint256 used;
        for (uint256 i; i < n; ++i) {
            uint256 m = i * MEMBER;
            uint256 index = uint16(bytes2(rows[m:]));
            uint8 flags = uint8(rows[m + 74]);
            if (index >= size || flags > 2) revert BadCommittee();
            uint256 count = uint16(bytes2(v[158 + 2 * i:]));
            if (count == 0) continue;
            bytes memory point = _key(proof.points, i, bytes32(rows[m + 2:]));
            // CheckpointBls.key returns 128 bytes. One scalar follows it.
            assembly ("memory-safe") {
                let dest := add(add(signers, 32), used)
                mcopy(dest, add(point, 32), 128)
                mstore(add(dest, 128), count)
            }
            used += 160;
            uint256 mask = uint256(1) << (index % 256);
            if (bits[index / 256] & mask != 0) continue;
            bits[index / 256] |= mask;
            ++r.first;
            uint64 weight = uint64(bytes8(rows[m + 66:]));
            if (matches && flags == 2 && weight > 0) {
                ++r.credited;
                r.added += weight;
            }
        }
        assembly ("memory-safe") {
            mstore(signers, used)
        }
        CheckpointBls.verify(r.digest, signers, v[v.length - 96:], proof.affine);
        for (uint256 i; i < (size + 255) / 256; ++i) {
            if (bits[i] != seen[i]) seen[i] = bits[i];
        }
    }

    /// The test's ordered log binds item bytes and inclusion time. This
    /// commitment is a stand-in for independently authenticated block bodies.
    function consume(Evidence calldata proof) external returns (Report memory r) {
        if (
            remaining == 0 || proof.included <= last
                || keccak256(abi.encode(proof.included, keccak256(proof.wire), proof.next)) != remaining
        ) {
            revert BadOrder();
        }
        _verify(proof, _layout(proof), r);
        total += r.added;
        if (total > weights.x) revert BadVote();
        if (proof.included < FIRST + 8) {
            timely = total;
            r.current = total;
        } else {
            r.previous = total;
        }
        last = proof.included;
        remaining = proof.next;
        emit Included(last, r.digest, r.added, r.first, r.credited);
    }
}
