// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// @notice Local opening of native daily metadata. The caller independently
/// authenticates the root for the intended day. Anyone can supply the bytes.
/// @dev No signature, pubkey, proposer draw, state transition or fork check.
contract Population {
    error WrongRoot();
    error WrongRows();
    error WrongBranch();
    error WrongOffset();

    uint32 public constant CHUNK = 1024;
    uint32 public constant MAX_KEYS = 4096;
    uint256 private constant ROW = 73;

    struct Header {
        uint32 day;
        uint32 keys;
        bytes32 top;
        uint64 w;
        uint64 x;
        uint64 f;
    }

    struct Entry {
        bytes32 keyId;
        bytes32 account;
        uint64 weight;
        uint8 flags;
    }

    struct Progress {
        bytes32 last;
        uint32 next;
        uint64 w;
        uint64 x;
        uint64 f;
        bool complete;
    }

    mapping(bytes32 => Progress) public progress;

    event Accepted(bytes32 indexed root, uint32 offset, uint32 next, bool complete);

    constructor() {
        if (block.chainid != 31337) revert WrongRoot();
    }

    /// Return the exact seven ABI words bound by the native roster root.
    function preimage(bytes32 root, Header calldata h) public pure returns (bytes memory encoded) {
        if (root == 0 || h.keys == 0 || h.keys > MAX_KEYS || h.w == 0 || uint256(h.x) + h.f > h.w) {
            revert WrongRoot();
        }
        encoded = abi.encode(keccak256("6529.ChainRosterRoot.v1"), h.day, h.keys, h.top, h.w, h.x, h.f);
        if (keccak256(encoded) != root) revert WrongRoot();
    }

    /// Each preimage is a fixed number of ABI words. Reuse the same six
    /// words during a scan instead of allocating a new buffer at every node.
    function _row(bytes calldata data, uint256 p, Entry memory e, bytes32[6] memory words)
        private
        pure
        returns (bytes32 hash)
    {
        e.keyId = bytes32(data[p:p + 32]);
        e.account = bytes32(data[p + 32:p + 64]);
        e.weight = uint64(bytes8(data[p + 64:p + 72]));
        e.flags = uint8(data[p + 72]);
        // First-day and active are mutually exclusive. All higher bits are reserved.
        if (e.flags > 2) revert WrongRows();
        words[0] = keccak256("6529.ChainRosterLeaf.v1");
        words[1] = e.keyId;
        words[2] = e.account;
        words[3] = bytes32(uint256(e.weight));
        words[4] = bytes32(uint256(e.flags & 1));
        words[5] = bytes32(uint256(e.flags >> 1));
        assembly ("memory-safe") {
            hash := keccak256(words, 192)
        }
    }

    function _pair(bytes32[6] memory words, bytes32 left, uint64 lw, bytes32 right, uint64 rw)
        private
        pure
        returns (bytes32 hash)
    {
        words[0] = keccak256("6529.MerkleSumNode.v1");
        words[1] = left;
        words[2] = bytes32(uint256(lw));
        words[3] = right;
        words[4] = bytes32(uint256(rw));
        assembly ("memory-safe") {
            hash := keccak256(words, 160)
        }
    }

    /// Ordered contiguous leaves. An odd last node advances unchanged.
    /// The caller bounds the exact row count before invoking this function.
    function _scan(bytes calldata rows, Progress memory p) private pure returns (bytes32 top, uint64 sum) {
        uint256 size = rows.length / ROW;
        bytes32[] memory hashes = new bytes32[](size);
        uint64[] memory sums = new uint64[](size);
        Entry memory e;
        bytes32[6] memory words;
        for (uint256 i; i < size; ++i) {
            hashes[i] = _row(rows, ROW * i, e, words);
            if ((i != 0 || p.next != 0) && p.last >= e.keyId) revert WrongRows();
            p.last = e.keyId;
            if (e.flags == 2) p.x += e.weight;
            if (e.flags == 1) p.f += e.weight;
            sums[i] = e.weight;
        }
        while (size > 1) {
            for (uint256 i; i < size; i += 2) {
                if (i + 1 == size) {
                    hashes[i / 2] = hashes[i];
                    sums[i / 2] = sums[i];
                } else {
                    hashes[i / 2] = _pair(words, hashes[i], sums[i], hashes[i + 1], sums[i + 1]);
                    sums[i / 2] = sums[i] + sums[i + 1];
                }
            }
            size = (size + 1) / 2;
        }
        p.w += sums[0];
        return (hashes[0], sums[0]);
    }

    function _totals(Header calldata h, Progress memory p) private pure {
        if (p.x != h.x || p.f != h.f || p.w != h.w) revert WrongRows();
    }

    /// Stateless full-list check. A successful call returns the LT-sum top.
    function verify(bytes32 root, Header calldata h, bytes calldata rows) external pure returns (bytes32 top) {
        preimage(root, h);
        if (rows.length != ROW * h.keys) revert WrongRows();
        Progress memory p;
        (top,) = _scan(rows, p);
        _totals(h, p);
        if (top != h.top) revert WrongRows();
    }

    /// Siblings are packed hash || uint64be sum from the bottom up.
    /// Position and width determine every side and every omitted sibling.
    function _branch(Header calldata h, uint256 i, uint256 width, bytes32 hash, uint64 weight, bytes calldata path)
        private
        pure
        returns (uint64 beforeWeight)
    {
        uint256 cursor;
        bytes32[6] memory words;
        while (width > 1) {
            if ((i ^ 1) < width) {
                if (cursor + 40 > path.length) revert WrongBranch();
                bytes32 other = bytes32(path[cursor:cursor + 32]);
                uint64 sum = uint64(bytes8(path[cursor + 32:cursor + 40]));
                if ((i & 1) != 0) {
                    hash = _pair(words, other, sum, hash, weight);
                    beforeWeight += sum;
                } else {
                    hash = _pair(words, hash, weight, other, sum);
                }
                weight += sum;
                cursor += 40;
            }
            i /= 2;
            width = (width + 1) / 2;
        }
        if (cursor != path.length || hash != h.top || weight != h.w) revert WrongBranch();
    }

    /// Open a zero-based index and its cumulative weight in key-ID order.
    /// A single path does not establish global ordering or eligibility.
    function member(bytes32 root, Header calldata h, uint32 index, bytes calldata row, bytes calldata path)
        external
        pure
        returns (Entry memory e, uint64 beforeWeight)
    {
        preimage(root, h);
        if (index >= h.keys || row.length != ROW) revert WrongRows();
        bytes32[6] memory words;
        bytes32 hash = _row(row, 0, e, words);
        beforeWeight = _branch(h, index, h.keys, hash, e.weight, path);
    }

    /// Each segment independently opens its exact subtree under h.top.
    /// A shorter tail rises to the same level by the native odd-carry rule.
    /// Only the final segment can set complete, after comparing all totals.
    function append(bytes32 root, Header calldata h, uint32 offset, bytes calldata rows, bytes calldata path)
        external
        returns (bool)
    {
        preimage(root, h);
        Progress memory p = progress[root];
        if (h.keys <= CHUNK || offset != p.next || offset >= h.keys || offset % CHUNK != 0) revert WrongOffset();
        uint32 count = h.keys - offset;
        if (count > CHUNK) count = CHUNK;
        if (rows.length != ROW * count) revert WrongRows();
        (bytes32 hash, uint64 sum) = _scan(rows, p);
        _branch(h, offset / CHUNK, (h.keys + CHUNK - 1) / CHUNK, hash, sum, path);
        p.next += count;
        if (p.next == h.keys) {
            _totals(h, p);
            p.complete = true;
        }
        progress[root] = p;
        emit Accepted(root, offset, p.next, p.complete);
        return p.complete;
    }
}
