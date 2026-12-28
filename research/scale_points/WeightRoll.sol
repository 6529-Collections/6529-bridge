// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PageVote} from "./PageVote.sol";

/// Standalone synthetic day 20747. Open a new active, non-first weighted
/// roster under a caller-supplied root. Only a complete match of every ordered
/// key ID permits reading the earlier validated coordinates. This never accepts
/// a new consensus root or transfers duties, participation, or voting weight.
contract WeightRoll {
    error BadRoster();
    error BadOffset();
    error BadProof();
    error ChangedOrder();
    error Unavailable();

    uint32 private constant CHUNK = 1024;
    uint32 private constant ROW = 73;

    struct Scan {
        bytes32 lastId;
        bytes32 order;
        uint64 weight;
        uint32 next;
    }

    PageVote public immutable source;
    uint32 public immutable size;
    bytes32 public immutable originalOrder;

    // False opens metadata only for the matched cost comparison.
    mapping(bytes32 => mapping(bool => Scan)) public progress;

    constructor(PageVote source_) {
        if (block.chainid != 31337 || source_.next() != source_.size()) revert BadRoster();
        source = source_;
        size = source_.size();
        originalOrder = source_.ordered();
    }

    function reusable(bytes32 expected) public view returns (bool) {
        return progress[expected][true].next == size;
    }

    function points(bytes32 expected, uint32 pageIndex) external view returns (bytes memory) {
        if (!reusable(expected)) revert Unavailable();
        return source.points(pageIndex);
    }

    function _pair(bytes32 left, uint64 lw, bytes32 right, uint64 rw) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.MerkleSumNode.v1"), left, lw, right, rw));
    }

    function _subtree(bytes32[] memory nodes, uint64[] memory sums) private pure returns (bytes32, uint64) {
        for (uint256 width = nodes.length; width > 1; width = (width + 1) / 2) {
            for (uint256 i; i < width; i += 2) {
                if (i + 1 == width) {
                    nodes[i / 2] = nodes[i];
                    sums[i / 2] = sums[i];
                } else {
                    nodes[i / 2] = _pair(nodes[i], sums[i], nodes[i + 1], sums[i + 1]);
                    sums[i / 2] = sums[i] + sums[i + 1];
                }
            }
        }
        return (nodes[0], sums[0]);
    }

    /// Existing siblings only. Every sibling is a digest and uint64be sum.
    function _total(bytes32 expected, uint32 offset, bytes32 digest, uint64 sum, bytes calldata path)
        private
        view
        returns (uint64)
    {
        uint256 pos;
        for (uint256 span = CHUNK; span < size; span *= 2) {
            uint256 sibling = (offset / span ^ 1) * span;
            if (sibling >= size) continue;
            if (pos + 40 > path.length) revert BadProof();
            bytes32 hash = bytes32(path[pos:]);
            uint64 weight = uint64(bytes8(path[pos + 32:]));
            digest = sibling < offset ? _pair(hash, weight, digest, sum) : _pair(digest, sum, hash, weight);
            sum += weight;
            pos += 40;
        }
        if (
            pos != path.length
                || expected
                    != keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"), 20747, size, digest, sum, sum, 0))
        ) revert BadProof();
        return sum;
    }

    /// Each 73-byte row contains the ID, account, uint64be weight and flags.
    /// The count follows from the immutable size and the exact scan position.
    function append(bytes32 expected, bool reuse, uint32 offset, bytes calldata rows, bytes calldata path)
        external
        returns (bool done)
    {
        Scan memory scan = progress[expected][reuse];
        if (offset != scan.next || offset >= size || offset % CHUNK != 0) revert BadOffset();
        uint32 n = size - offset;
        if (n > CHUNK) n = CHUNK;
        if (rows.length != ROW * n) revert BadRoster();
        bytes32[] memory nodes = new bytes32[](n);
        uint64[] memory sums = new uint64[](n);
        for (uint32 i; i < n; ++i) {
            uint256 p = i * ROW;
            bytes32 key = bytes32(rows[p:]);
            uint64 weight = uint64(bytes8(rows[p + 64:]));
            if ((offset + i != 0 && scan.lastId >= key) || weight == 0 || rows[p + 72] != 0x02) revert BadRoster();
            nodes[i] = keccak256(
                abi.encode(keccak256("6529.ChainRosterLeaf.v1"), key, bytes32(rows[p + 32:]), weight, false, true)
            );
            sums[i] = weight;
            scan.lastId = key;
            if (reuse) scan.order = keccak256(abi.encode(scan.order, key));
        }
        (bytes32 digest, uint64 sum) = _subtree(nodes, sums);
        uint64 total = _total(expected, offset, digest, sum, path);
        scan.next += n;
        scan.weight += sum;
        done = scan.next == size;
        if (done) {
            if (scan.weight != total) revert BadProof();
            if (reuse && scan.order != originalOrder) revert ChangedOrder();
        }
        progress[expected][reuse] = scan;
    }
}
