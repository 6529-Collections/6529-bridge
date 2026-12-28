// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointBls} from "../CheckpointBls.sol";

interface IUnitDraw {
    function network() external view returns (bytes32);
    function root() external view returns (bytes32);
    function size() external view returns (uint32);
    function complete() external view returns (bool);
    function slice(uint64 slot, bytes32 seedMix, uint32 offset) external view returns (bytes32);
}

/// @notice Precheck one exact, full-committee Rule 1 VoteItem under a UnitRoster.
/// @dev A consumer must authenticate the roster, seed, signed block inclusion,
/// timing, source, target and first participation. This cache grants no credit.
/// Native registration is responsible for possession of the voting keys.
contract UnitVote {
    error BadRoster();
    error BadItem();
    error BadCommittee();
    error BadOffset();
    error BadPoints();
    error Incomplete();
    error AlreadyVerified();

    uint32 private constant SLICE = 200;
    uint256 private constant POINT = 144;

    address public immutable roster;
    bytes32 public immutable network;
    bytes32 public immutable root;
    uint32 public immutable size;

    struct Work {
        uint32 next;
        uint64 signers;
        bool verified;
        bytes sum;
    }

    mapping(bytes32 => Work) private ballots;
    event Verified(bytes32 indexed seedMix, bytes32 indexed itemHash, bytes32 indexed digest, uint64 participants);

    constructor(address roster_) {
        if (block.chainid != 31337 || roster_.code.length == 0) revert BadRoster();
        roster = roster_;
        IUnitDraw draw = IUnitDraw(roster_);
        network = draw.network();
        root = draw.root();
        size = draw.size();
        if (network == 0 || root == 0 || size == 0 || size > 13796) revert BadRoster();
    }

    function _work(bytes32 seedMix, bytes calldata item) private view returns (Work storage) {
        // The exact item commits to the duty slot, ordering, counts and compressed signature.
        return ballots[keccak256(abi.encode(roster, network, root, seedMix, keccak256(item)))];
    }

    /// A different relay can continue a partial job. No signer total is published here.
    function progress(bytes32 seedMix, bytes calldata item) external view returns (uint32 next, bool verified) {
        Work storage w = _work(seedMix, item);
        return (w.next, w.verified);
    }

    function checked(bytes32 seedMix, bytes calldata item) external view returns (uint64 participantCount) {
        Work storage w = _work(seedMix, item);
        if (!w.verified) revert Incomplete();
        return w.signers;
    }

    function _nonempty(bytes calldata item, uint64 slot, uint256 groups) private view {
        // Native committee boundaries need not coincide with the 200-key transport slices.
        uint256 j = slot % 8;
        uint256 before = size * j / 8;
        uint256 i;
        for (uint256 c = 1; c <= groups; ++c) {
            uint256 end = size * (j * groups + c) / (8 * groups) - before;
            while (i < end && uint16(bytes2(item[158 + i * 2:])) == 0) ++i;
            if (i == end) revert BadCommittee();
            i = end;
        }
    }

    function _layout(bytes calldata item) private view returns (uint64 slot, uint32 n) {
        if (item.length < 256) revert BadItem();
        slot = uint64(bytes8(item[:8]));
        if (
            slot < 63 || slot > 71 || uint64(bytes8(item[40:])) >= slot / 8 || uint64(bytes8(item[80:])) != slot / 8
                || bytes32(item[120:]) != root
        ) revert BadItem();
        // The slot is in [63, 71], so its remainder fits in three bits.
        // forge-lint: disable-next-line(unsafe-typecast)
        uint32 j = uint32(slot % 8);
        n = size * (j + 1) / 8 - size * j / 8;
        uint256 groups = (size + 1599) / 1600;
        if (
            item.length != 254 + 2 * n || uint32(bytes4(item[154:])) != n
                || uint16(bytes2(item[152:])) != 2 ** groups - 1
        ) revert BadCommittee();
        _nonempty(item, slot, groups);
    }

    function _extend(Work storage w, bytes calldata item, uint32 offset, bytes calldata points, bytes32 committee)
        private
    {
        uint256 n = points.length / POINT;
        bytes32[] memory ids = new bytes32[](n);
        bytes memory input = new bytes((n + 1) * 160);
        uint256 used;
        if (w.sum.length != 0) {
            bytes memory prior = w.sum;
            assembly ("memory-safe") {
                mcopy(add(input, 32), add(prior, 32), 128)
                mstore(add(input, 160), 1)
            }
            used = 160;
        }
        uint64 signers;
        for (uint256 i; i < n; ++i) {
            uint256 p = i * POINT;
            bytes calldata compressed = points[p:p + 48];
            ids[i] = keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(compressed)));
            // Validate even an omitted key's encoding and position in the committed slice.
            bytes memory point = CheckpointBls.key(compressed, points[p + 48:p + POINT]);
            uint256 count = uint16(bytes2(item[158 + 2 * (offset + i):]));
            if (count == 0) continue;
            assembly ("memory-safe") {
                let dest := add(add(input, 32), used)
                mcopy(dest, add(point, 32), 128)
                mstore(add(dest, 128), count)
            }
            used += 160;
            ++signers;
        }
        bytes32 actual;
        assembly ("memory-safe") {
            actual := keccak256(add(ids, 32), mul(n, 32))
            mstore(input, used)
        }
        if (committee == 0 || actual != committee) revert BadCommittee();
        if (signers != 0) {
            // EIP-2537 G1MSM. The prior sum enters once; each new scalar is its native count.
            (bool ok, bytes memory sum) = address(0x0c).staticcall(input);
            if (!ok || sum.length != 128) revert CheckpointBls.PrecompileFailed(0x0c);
            w.sum = sum;
            w.signers += signers;
        }
    }

    /// Supply one contiguous slice of compressed (48 B) and affine (96 B) key pairs.
    function prepare(bytes32 seedMix, bytes calldata item, uint32 offset, bytes calldata points)
        external
        returns (uint32 next)
    {
        Work storage w = _work(seedMix, item);
        if (w.verified) revert AlreadyVerified();
        (uint64 slot, uint32 n) = _layout(item);
        if (offset != w.next || offset >= n || offset % SLICE != 0) revert BadOffset();
        next = n - offset > SLICE ? offset + SLICE : n;
        if (points.length != (next - offset) * POINT) revert BadPoints();
        IUnitDraw draw = IUnitDraw(roster);
        if (!draw.complete()) revert BadRoster();
        _extend(w, item, offset, points, draw.slice(slot, seedMix, offset));
        w.next = next;
    }

    function verify(bytes32 seedMix, bytes calldata item, bytes calldata affine)
        external
        returns (uint64 participantCount)
    {
        Work storage w = _work(seedMix, item);
        if (w.verified) revert AlreadyVerified();
        if (w.next == 0 || w.next != uint32(bytes4(item[154:])) || w.signers == 0) revert Incomplete();
        bytes32 digest = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"),
                network,
                uint64(bytes8(item[:8])),
                bytes32(item[8:]),
                uint64(bytes8(item[40:])),
                bytes32(item[48:]),
                uint64(bytes8(item[80:])),
                bytes32(item[88:]),
                root
            )
        );
        // Only a complete, paired aggregate makes the immutable ballot readable.
        CheckpointBls.verify(digest, bytes.concat(w.sum, bytes32(uint256(1))), item[item.length - 96:], affine);
        delete w.sum;
        w.verified = true;
        participantCount = w.signers;
        emit Verified(seedMix, keccak256(item), digest, participantCount);
    }
}
