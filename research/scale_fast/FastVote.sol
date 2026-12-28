// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointBls} from "../../test/r19/CheckpointBls.sol";
import {UnitRoster, UnitPage} from "../../test/r19/scale/UnitRoster.sol";

/// Local standalone cost experiment. This verifies ballots only. The consumer
/// authenticates the UnitRoster instance, seed and inclusion as in UnitVote.
contract FastVote {
    error BadRoster();
    error BadItem();
    error BadCommittee();
    error BadOffset();
    error BadKey();
    error Incomplete();
    error AlreadyVerified();
    error BadPage();

    UnitRoster public immutable roster;
    bytes32 public immutable network;
    bytes32 public immutable root;
    uint32 public immutable size;
    uint32 public next;
    address[] private pages;
    bytes32 public ordered;
    mapping(bytes32 => uint64) private results;
    uint32 private constant PAGE = 200;

    event Verified(bytes32 indexed seedMix, bytes32 indexed itemHash, bytes32 indexed digest, uint64 participants);

    constructor(address roster_) {
        if (block.chainid != 31337 || roster_.code.length == 0) revert BadRoster();
        UnitRoster source = UnitRoster(roster_);
        roster = source;
        network = source.network();
        root = source.root();
        size = source.size();
        if (network == 0 || root == 0 || size == 0 || size > 13796) revert BadRoster();
    }

    function _id(bytes32 seedMix, bytes calldata item) private view returns (bytes32) {
        return keccak256(abi.encode(roster, network, root, seedMix, keccak256(item)));
    }

    function verified(bytes32 seedMix, bytes calldata item) external view returns (bool) {
        return results[_id(seedMix, item)] != 0;
    }

    function checked(bytes32 seedMix, bytes calldata item) external view returns (uint64 n) {
        n = results[_id(seedMix, item)];
        if (n == 0) revert Incomplete();
    }

    /// A complete cache exposes unpadded affine coordinates in roster order.
    /// Reuse under a new roster requires independently matching every key ID.
    function points(uint32 pageIndex) external view returns (bytes memory result) {
        if (next != size || !roster.complete()) revert Incomplete();
        if (pageIndex >= pages.length) revert BadOffset();
        address page = pages[pageIndex];
        uint32 n = size - pageIndex * PAGE;
        if (n > PAGE) n = PAGE;
        if (page.code.length != 1 + 96 * n) revert BadPage();
        result = new bytes(96 * n);
        assembly ("memory-safe") {
            extcodecopy(page, add(result, 32), 1, mload(result))
        }
    }

    /// Pages cover consecutive roster indices. Each entry supplies the
    /// compressed public key followed by its unpadded affine coordinates.
    function append(uint32 offset, bytes calldata keys) external {
        if (!roster.complete()) revert BadRoster();
        if (next != offset || offset >= size || offset % PAGE != 0) revert BadOffset();
        uint32 n = size - offset;
        if (n > PAGE) n = PAGE;
        if (keys.length != 144 * n) revert BadOffset();
        bytes memory data = new bytes(1 + 96 * n);
        // Bind all ordered IDs without depending on a particular page size.
        bytes32 order = ordered;
        for (uint32 i; i < n; ++i) {
            uint256 pos = 144 * i;
            bytes calldata compressed = keys[pos:pos + 48];
            bytes32 id = keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(compressed)));
            if (id != roster.key(offset + i)) revert BadKey();
            order = keccak256(abi.encode(order, id));
            bytes memory key = CheckpointBls.key(compressed, keys[pos + 48:pos + 144]);
            // Only store the validated 48-byte coordinates, stripped of G1 padding.
            assembly ("memory-safe") {
                let p := add(add(data, 33), mul(i, 96))
                mcopy(p, add(key, 48), 48)
                mcopy(add(p, 48), add(key, 112), 48)
            }
        }
        address page = address(new UnitPage(data));
        if (page.code.length != data.length || page.codehash != keccak256(data)) revert BadPage();
        pages.push(page);
        ordered = order;
        next += n;
    }

    function _nonempty(bytes calldata item, uint64 slot, uint256 groups) private view {
        // Native committee boundaries need not coincide with the 200-key point pages.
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

    function _signers(bytes calldata item, bytes calldata order, uint256 n) private view returns (bytes memory keys) {
        keys = new bytes(n * 160);
        uint256 used;
        for (uint256 i; i < n; ++i) {
            uint256 count = uint16(bytes2(item[158 + 2 * i:]));
            if (count == 0) continue;
            uint256 index = uint16(bytes2(order[2 * i:]));
            if (index >= size) revert BadCommittee();
            address page = pages[index / PAGE];
            uint256 pos = 1 + 96 * (index % PAGE);
            // The new buffer has zeroed padding at both coordinate starts.
            assembly ("memory-safe") {
                let out := add(add(keys, 32), used)
                extcodecopy(page, add(out, 16), pos, 48)
                extcodecopy(page, add(out, 80), add(pos, 48), 48)
                mstore(add(out, 128), count)
            }
            used += 160;
        }
        assembly ("memory-safe") { mstore(keys, used) }
    }

    /// Each big-endian uint16 count must be zero or one. Check 16 counts
    /// per full word, then stop at the exact boundary before the signature.
    function _unitCounts(bytes calldata item, uint256 n) private pure returns (bool) {
        uint256 nonUnit = ~(type(uint256).max / type(uint16).max);
        uint256 i;
        for (; i + 16 <= n; i += 16) {
            if (uint256(bytes32(item[158 + 2 * i:])) & nonUnit != 0) return false;
        }
        for (; i < n; ++i) {
            if (uint16(bytes2(item[158 + 2 * i:])) > 1) return false;
        }
        return true;
    }

    /// Page installation checked every key with CheckpointBls.key. For unit
    /// counts, keep a padded G1 sum and one next point in a fixed scratch pair.
    /// The original verifier still validates the final sum and signature.
    function _collect(bytes calldata item, bytes calldata order, uint256 n)
        internal
        view
        returns (bytes memory keys, uint64 participants)
    {
        if (!_unitCounts(item, n)) {
            keys = _signers(item, order, n);
            // At most 1,725 entries per native duty.
            // forge-lint: disable-next-line(unsafe-typecast)
            return (keys, uint64(keys.length / 160));
        }
        keys = new bytes(256);
        uint256 used;
        for (uint256 i; i < n; ++i) {
            if (uint16(bytes2(item[158 + 2 * i:])) == 0) continue;
            uint256 index = uint16(bytes2(order[2 * i:]));
            if (index >= size) revert BadCommittee();
            address page = pages[index / PAGE];
            uint256 pos = 1 + 96 * (index % PAGE);
            bool ok = true;
            assembly ("memory-safe") {
                let pair := add(keys, 32)
                let out := pair
                if used { out := add(pair, 128) }
                extcodecopy(page, add(out, 16), pos, 48)
                extcodecopy(page, add(out, 80), add(pos, 48), 48)
                if used {
                    ok := staticcall(gas(), 0x0b, pair, 256, pair, 128)
                    ok := and(ok, eq(returndatasize(), 128))
                }
            }
            if (!ok) revert CheckpointBls.PrecompileFailed(0x0b);
            ++used;
        }
        if (used == 0) revert BadCommittee();
        // Supply just the summed point and a scalar of one to the original MSM.
        assembly ("memory-safe") {
            mstore(keys, 160)
            mstore(add(keys, 160), 1)
        }
        // At most 1,725 entries per native duty.
        // forge-lint: disable-next-line(unsafe-typecast)
        participants = uint64(used);
    }

    /// Order is the native concatenated committee draw, encoded as uint16be
    /// roster positions including omitted members. The votes must carry the full
    /// committee mask. The caller must independently authenticate this seed.
    function verify(bytes32 seedMix, bytes calldata item, bytes calldata affine, bytes calldata order)
        external
        returns (uint64 participantCount)
    {
        if (next != size || !roster.complete()) revert Incomplete();
        bytes32 id = _id(seedMix, item);
        if (results[id] != 0) revert AlreadyVerified();
        (uint64 slot, uint32 n) = _layout(item);
        if (order.length != 2 * n || keccak256(order) != roster.indices(slot, seedMix)) revert BadCommittee();
        (bytes memory keys, uint64 count) = _collect(item, order, n);
        bytes32 digest = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"),
                network,
                slot,
                bytes32(item[8:]),
                uint64(bytes8(item[40:])),
                bytes32(item[48:]),
                uint64(bytes8(item[80:])),
                bytes32(item[88:]),
                root
            )
        );
        CheckpointBls.verify(digest, keys, item[item.length - 96:], affine);
        results[id] = count;
        emit Verified(seedMix, keccak256(item), digest, count);
        return count;
    }
}
