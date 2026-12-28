// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// The runtime is STOP followed by the ordered key identifiers.
contract UnitPage {
    constructor(bytes memory data) {
        assembly ("memory-safe") {
            return(add(data, 32), mload(data))
        }
    }
}

/// @notice Synthetic Rule 1, stock 30-second clock, day 20746. Each entry
/// has weight one, active=true, first=false. The consumer authenticates
/// the constructor pins and selects the consensus seed mix for each epoch.
/// This cache authenticates neither key possession nor the seed mix itself.
contract UnitRoster {
    error BadRoster();
    error BadOffset();
    error BadProof();
    error BadPage();
    error MissingDuty();

    uint256 private constant PAGE = 512;
    uint256 private constant ROW = 73;
    uint256 private constant SLICE = 200;

    bytes32 public immutable network;
    bytes32 public immutable root;
    uint32 public immutable size;
    uint32 public next;
    bytes32 private last;
    address[] private pages;

    // At most ceil(13796/8) = 1725 identifiers per duty. The first
    // word commits to the indices, followed by up to nine 200-ID slices.
    mapping(bytes32 => bytes32[80]) private draws;
    mapping(bytes32 => bool) private ready;

    constructor(bytes32 network_, bytes32 root_, uint32 n_) {
        if (block.chainid != 31337 || network_ == 0 || root_ == 0 || n_ == 0 || n_ > 13796) revert BadRoster();
        network = network_;
        root = root_;
        size = n_;
    }

    function complete() public view returns (bool) {
        return next == size;
    }

    function key(uint32 index) external view returns (bytes32 id) {
        if (!complete() || index >= size) revert BadOffset();
        address page = pages[index / PAGE];
        uint256 pos = 1 + 32 * (index % PAGE);
        assembly ("memory-safe") {
            extcodecopy(page, 0, pos, 32)
            id := mload(0)
        }
    }

    function _pair(bytes32[6] memory scratch, bytes32 left, uint256 lw, bytes32 right, uint256 rw)
        private
        pure
        returns (bytes32 result)
    {
        scratch[0] = keccak256("6529.MerkleSumNode.v1");
        scratch[1] = left;
        scratch[2] = bytes32(lw);
        scratch[3] = right;
        scratch[4] = bytes32(rw);
        assembly ("memory-safe") {
            result := keccak256(scratch, 160)
        }
    }

    /// A unit-weight LT-sum subtree has weight equal to the number of its
    /// leaves. Only the rightmost sibling can be short. Odd tails carry.
    function _subtree(bytes32[] memory nodes, bytes32[6] memory scratch) private pure returns (bytes32) {
        uint256 width = nodes.length;
        for (uint256 span = 1; width > 1; span *= 2) {
            for (uint256 i; i < width; i += 2) {
                if (i + 1 == width) {
                    nodes[i / 2] = nodes[i];
                } else {
                    uint256 remaining = nodes.length - (i + 1) * span;
                    nodes[i / 2] = _pair(scratch, nodes[i], span, nodes[i + 1], remaining < span ? remaining : span);
                }
            }
            width = (width + 1) / 2;
        }
        return nodes[0];
    }

    function _check(uint256 offset, uint256 count, bytes32 hash, bytes calldata path, bytes32[6] memory scratch)
        private
        view
    {
        uint256 n = size;
        uint256 cursor;
        for (uint256 span = PAGE; span < n; span *= 2) {
            uint256 other = (offset / span ^ 1) * span;
            if (other >= n) continue;
            if (cursor + 32 > path.length) revert BadProof();
            bytes32 sibling = bytes32(path[cursor:cursor + 32]);
            cursor += 32;
            uint256 sum = n - other < span ? n - other : span;
            hash =
                other < offset ? _pair(scratch, sibling, sum, hash, count) : _pair(scratch, hash, count, sibling, sum);
            count += sum;
        }
        if (
            count != n || cursor != path.length
                || keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"), 20746, n, hash, n, n, 0)) != root
        ) revert BadProof();
    }

    /// Public ordered scan. The 73 bytes are key ID, account, uint64be
    /// weight and flags. The path contains only existing sibling hashes.
    function append(uint32 offset, bytes calldata rows, bytes calldata path) external {
        if (offset != next || offset >= size || offset % PAGE != 0) revert BadOffset();
        uint256 count = size - offset;
        if (count > PAGE) count = PAGE;
        if (rows.length != count * ROW) revert BadRoster();
        bytes memory data = new bytes(1 + 32 * count);
        bytes32[] memory nodes = new bytes32[](count);
        bytes32[6] memory scratch;
        scratch[0] = keccak256("6529.ChainRosterLeaf.v1");
        scratch[3] = bytes32(uint256(1));
        scratch[5] = bytes32(uint256(1));
        bytes32 prev = last;
        for (uint256 i; i < count; ++i) {
            uint256 p = ROW * i;
            bytes32 id = bytes32(rows[p:p + 32]);
            if ((i + offset != 0 && prev >= id) || bytes9(rows[p + 64:p + 73]) != hex"000000000000000102") {
                revert BadRoster();
            }
            scratch[1] = id;
            scratch[2] = bytes32(rows[p + 32:p + 64]);
            assembly ("memory-safe") {
                mstore(add(add(data, 33), shl(5, i)), id)
                mstore(add(add(nodes, 32), shl(5, i)), keccak256(scratch, 192))
            }
            prev = id;
        }
        _check(offset, count, _subtree(nodes, scratch), path, scratch);
        address page = address(new UnitPage(data));
        if (page.code.length != data.length || page.codehash != keccak256(data)) revert BadPage();
        pages.push(page);
        last = prev;
        // count <= size - offset, and every authenticated entry adds one to W and X.
        // forge-lint: disable-next-line(unsafe-typecast)
        next = offset + uint32(count);
    }

    function _seed(uint64 epoch, bytes32 seedMix) private view returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.ChainCommittees.v1"), network, epoch, seedMix));
    }

    function prepared(uint64 epoch, bytes32 seedMix) external view returns (bool) {
        return ready[_seed(epoch, seedMix)];
    }

    function _copy() private view returns (bytes32[] memory ids) {
        ids = new bytes32[](size);
        uint256 i;
        while (i < ids.length) {
            address page = pages[i / PAGE];
            uint256 count = ids.length - i;
            if (count > PAGE) count = PAGE;
            assembly ("memory-safe") {
                extcodecopy(page, add(add(ids, 32), shl(5, i)), 1, shl(5, count))
            }
            i += count;
        }
    }

    /// Native Fisher-Yates, high uint64 first, four draws per digest.
    /// Keep the permutation in words, then substitute IDs in place while
    /// serializing the indices. The last packed write has 30 spare bytes.
    function _shuffle(bytes32 seed, bytes32[] memory ids, bytes32[] memory order, bytes memory packed) private pure {
        bytes32[3] memory input = [keccak256("6529.ChainShuffle.v1"), seed, bytes32(0)];
        assembly ("memory-safe") {
            let n := mload(ids)
            let start := add(order, 32)
            for { let i := 0 } lt(i, n) { i := add(i, 1) } {
                mstore(add(start, shl(5, i)), i)
            }
            let pool := 0
            let remaining := n
            for { let m := 0 } gt(remaining, 1) { m := add(m, 1) } {
                if iszero(and(m, 3)) {
                    mstore(add(input, 64), shr(2, m))
                    pool := keccak256(input, 96)
                }
                let b := add(start, shl(5, mod(shr(192, pool), remaining)))
                pool := shl(64, pool)
                remaining := sub(remaining, 1)
                let a := add(start, shl(5, remaining))
                let tmp := mload(a)
                mstore(a, mload(b))
                mstore(b, tmp)
            }
            for { let i := 0 } lt(i, n) { i := add(i, 1) } {
                let pos := add(start, shl(5, i))
                let index := mload(pos)
                mstore(add(add(packed, 32), shl(1, i)), shl(240, index))
                mstore(pos, mload(add(add(ids, 32), shl(5, index))))
            }
        }
    }

    /// Concatenating the k committees of slot j cancels k at the
    /// endpoints, giving [floor(j*n/8), floor((j+1)*n/8)).
    function prepare(uint64 epoch, bytes32 seedMix) external {
        if (!complete() || epoch >= 360) revert BadRoster();
        bytes32 seed = _seed(epoch, seedMix);
        if (ready[seed]) return;
        uint256 n = size;
        bytes32[] memory order = new bytes32[](n);
        bytes memory packed = new bytes(n * 2 + 30);
        _shuffle(seed, _copy(), order, packed);
        bytes32[80] storage cache = draws[seed];
        for (uint256 j = epoch == 0 ? 1 : 0; j < 8; ++j) {
            uint256 pos = j * n / 8;
            uint256 end = (j + 1) * n / 8;
            if (pos == end) continue;
            bytes32 hash;
            assembly ("memory-safe") {
                hash := keccak256(add(add(packed, 32), shl(1, pos)), shl(1, sub(end, pos)))
            }
            uint256 k = j * 10;
            cache[k] = hash;
            while (pos < end) {
                uint256 count = end - pos;
                if (count > SLICE) count = SLICE;
                assembly ("memory-safe") {
                    hash := keccak256(add(add(order, 32), shl(5, pos)), shl(5, count))
                }
                cache[++k] = hash;
                pos += count;
            }
        }
        ready[seed] = true;
    }

    function _lookup(uint64 slot, bytes32 seedMix, uint256 offset, bool positions) private view returns (bytes32) {
        uint256 j = slot % 8;
        uint256 count = (j + 1) * size / 8 - j * size / 8;
        bytes32 seed = _seed(slot / 8, seedMix);
        if (slot == 0 || offset >= count || offset % SLICE != 0 || !ready[seed]) revert MissingDuty();
        return draws[seed][j * 10 + (positions ? 0 : 1 + offset / SLICE)];
    }

    function indices(uint64 slot, bytes32 seedMix) external view returns (bytes32) {
        return _lookup(slot, seedMix, 0, true);
    }

    function slice(uint64 slot, bytes32 seedMix, uint32 offset) external view returns (bytes32) {
        return _lookup(slot, seedMix, offset, false);
    }
}
