// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointBls} from "../../test/r19/CheckpointBls.sol";
import {UnitPage} from "../../test/r19/scale/UnitRoster.sol";

/// Local Trial 05. Only the replay contract can supply the authenticated
/// day and root. It accepts any sender and never assigns an operator.
contract SeatBook {
    error BadPage();
    error BadProof();
    error BadSeat();
    error MissingRoster();
    uint256 private constant N = 1000;
    uint256 private constant PAGE = 128;
    uint256 private constant STRIDE = 169;

    struct Day {
        bytes32 last;
        uint32 next;
        uint64 w;
        uint64 x;
        uint64 f;
        address[8] pages;
        uint64[8] sums;
    }

    address private immutable replay = msg.sender;
    mapping(uint32 => Day) private lists;

    function _pair(bytes32 l, uint64 a, bytes32 r, uint64 b) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.MerkleSumNode.v1"), l, a, r, b));
    }

    // Each proof is X and F, then the three existing siblings, leafward first.
    // Each sibling is its 32-byte digest and big-endian uint64 weight.
    function _prove(
        uint32 day, bytes32 root, uint32 offset, bytes32[] memory nodes, uint64[] memory sums,
        bytes calldata proof
    ) private pure returns (uint64 total) {
        for (uint256 n = nodes.length; n > 1; n = (n + 1) / 2) {
            for (uint256 i; i < n; i += 2) {
                if (i + 1 == n) {
                    nodes[i / 2] = nodes[i];
                    sums[i / 2] = sums[i];
                } else {
                    nodes[i / 2] = _pair(nodes[i], sums[i], nodes[i + 1], sums[i + 1]);
                    sums[i / 2] = sums[i] + sums[i + 1];
                }
            }
        }
        bytes32 node = nodes[0];
        total = sums[0];
        uint256 pos = 16;
        for (uint256 span = PAGE; span < N; span *= 2) {
            bytes32 sibling = bytes32(proof[pos:]);
            uint64 weight = uint64(bytes8(proof[pos + 32:]));
            node = offset & span == 0 ? _pair(node, total, sibling, weight) : _pair(sibling, weight, node, total);
            total += weight;
            pos += 40;
        }
        if (total == 0 || root != keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"),
            day, N, node, total, uint64(bytes8(proof)), uint64(bytes8(proof[8:]))))) revert BadProof();
    }

    /// A row is the native 122-byte public entry followed by 96 affine bytes.
    /// The last page has 104 entries. No lookup is available until all eight
    /// pages authenticate to the same finalized root, including W, X and F.
    function append(uint32 day, bytes32 root, uint32 offset, bytes calldata rows, bytes calldata proof)
        external returns (uint32 next, uint64 w, uint64 x, uint64 f)
    {
        Day storage d = lists[day];
        if (msg.sender != replay || block.chainid != 31337 || root == 0 || day < 20746 || day > 20747
            || offset != d.next || offset >= N || offset % PAGE != 0 || proof.length != 136) revert BadPage();
        uint256 n = offset + PAGE <= N ? PAGE : N - offset;
        if (rows.length != n * 218) revert BadPage();
        bytes32[] memory nodes = new bytes32[](n);
        uint64[] memory sums = new uint64[](n);
        bytes memory payload = new bytes(1 + STRIDE * n);
        bytes32 prev = d.last;
        for (uint256 i; i < n; ++i) {
            uint256 p = i * 218;
            bytes32 id = bytes32(rows[p:]);
            bytes calldata pubkey = rows[p + 32:p + 80];
            uint64 weight = uint64(bytes8(rows[p + 112:]));
            uint8 first = uint8(rows[p + 120]);
            uint8 eligible = uint8(rows[p + 121]);
            if ((i + offset != 0 && prev >= id) || uint256(first) + eligible > 1
                || id != keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(pubkey)))) revert BadSeat();
            nodes[i] = keccak256(abi.encode(keccak256("6529.ChainRosterLeaf.v1"), id, bytes32(rows[p + 80:]),
                weight, first == 1, eligible == 1));
            sums[i] = weight;
            w += weight;
            if (eligible == 1) x += weight;
            if (first == 1) f += weight;
            prev = id;
            bytes memory key = CheckpointBls.key(pubkey, rows[p + 122:p + 218]);
            assembly ("memory-safe") {
                let out := add(add(payload, 33), mul(i, STRIDE))
                mstore(out, id)
                mstore(add(out, 32), shl(192, weight))
                mstore8(add(out, 40), eligible)
                mcopy(add(out, 41), add(key, 32), 128)
            }
        }
        uint64 total = _prove(day, root, offset, nodes, sums, proof);
        address page = address(new UnitPage(payload));
        if (page.code.length != payload.length || page.codehash != keccak256(payload)) revert BadPage();
        d.pages[offset / PAGE] = page;
        d.sums[offset / PAGE] = w;
        d.last = prev;
        next = offset + uint32(n);
        d.next = next;
        d.w += w;
        d.x += x;
        d.f += f;
        if (next == N && (d.w != total || d.x != uint64(bytes8(proof)) || d.f != uint64(bytes8(proof[8:])))) {
            revert BadProof();
        }
        return (next, d.w, d.x, d.f);
    }

    function progress(uint32 day) external view returns (uint32) {
        return lists[day].next;
    }

    function _complete(uint32 day) private view returns (Day storage d) {
        d = lists[day];
        if (d.next != N) revert MissingRoster();
    }

    function _id(Day storage d, uint256 i) private view returns (bytes32 id) {
        address page = d.pages[i / PAGE];
        uint256 pos = 1 + STRIDE * (i % PAGE);
        assembly ("memory-safe") {
            extcodecopy(page, 0, pos, 32)
            id := mload(0)
        }
    }

    function position(uint32 day, bytes32 id) external view returns (uint256) {
        Day storage d = _complete(day);
        uint256 lo;
        uint256 hi = N;
        while (lo < hi) {
            uint256 mid = (lo + hi) / 2;
            bytes32 key = _id(d, mid);
            if (key == id) return mid;
            if (key < id) lo = mid + 1;
            else hi = mid;
        }
        return N;
    }

    function idsRange(uint32 day, uint32 start, uint32 count) external view returns (bytes32[] memory ids) {
        Day storage d = _complete(day);
        if (uint256(start) + count > N) revert BadSeat();
        ids = new bytes32[](count);
        for (uint256 i; i < count; ++i) ids[i] = _id(d, i + start);
    }

    function active(uint32 day, uint32 i) external view returns (uint64 w) {
        if (i >= N) revert BadSeat();
        address page = _complete(day).pages[i / PAGE];
        uint256 pos = 33 + STRIDE * (i % PAGE);
        assembly ("memory-safe") {
            extcodecopy(page, 0, pos, 9)
            w := mul(byte(8, mload(0)), shr(192, mload(0)))
        }
    }

    function activeWeights(uint32 day) external view returns (bytes memory weights) {
        Day storage d = _complete(day);
        weights = new bytes(8 * N);
        for (uint256 j; j < 8; ++j) {
            address page = d.pages[j];
            uint256 end = j == 7 ? 104 : PAGE;
            assembly ("memory-safe") {
                let out := add(add(weights, 32), mul(j, 1024))
                for { let i := 0 } lt(i, end) { i := add(i, 1) } {
                    extcodecopy(page, 0, add(33, mul(i, STRIDE)), 9)
                    if byte(8, mload(0)) { mcopy(add(out, mul(i, 8)), 0, 8) }
                }
            }
        }
    }

    /// Native rule 1 and rule 2 primary only. Selection weight is W, not X.
    function primary(uint32 day, bytes32 network, uint64 slot, bytes32 seed)
        external view returns (uint32 index, bytes32 id, bytes memory key)
    {
        Day storage d = _complete(day);
        uint256 r = uint256(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, slot, seed))) % d.w;
        for (uint256 j; j < 8; ++j) {
            uint256 sum = d.sums[j];
            if (r >= sum) {
                r -= sum;
                continue;
            }
            address page = d.pages[j];
            uint256 n = j == 7 ? 104 : PAGE;
            for (uint256 i; i < n; ++i) {
                uint256 pos = 1 + STRIDE * i;
                uint256 weight;
                assembly ("memory-safe") {
                    extcodecopy(page, 0, add(pos, 32), 8)
                    weight := shr(192, mload(0))
                }
                if (r < weight) {
                    key = new bytes(128);
                    assembly ("memory-safe") {
                        extcodecopy(page, 0, pos, 32)
                        id := mload(0)
                        extcodecopy(page, add(key, 32), add(pos, 41), 128)
                    }
                    return (uint32(j * PAGE + i), id, key);
                }
                r -= weight;
            }
        }
        revert BadSeat();
    }

    /// Same native shuffle as UnitRoster. There is one committee of 125
    /// positions per slot. No caller supplies a permutation or seat index.
    function committee(bytes32 network, uint64 slot, bytes32 seed) public pure returns (uint32[] memory indices) {
        if (slot == 0) revert BadSeat();
        bytes32[3] memory input = [keccak256("6529.ChainShuffle.v1"),
            keccak256(abi.encode(keccak256("6529.ChainCommittees.v1"), network, slot / 8, seed)), bytes32(0)];
        uint256[] memory order = new uint256[](N);
        indices = new uint32[](125);
        assembly ("memory-safe") {
            let start := add(order, 32)
            for { let i := 0 } lt(i, N) { i := add(i, 1) } {
                mstore(add(start, shl(5, i)), i)
            }
            let pool := 0
            let remaining := N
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
            mcopy(add(indices, 32), add(start, mul(and(slot, 7), 4000)), 4000)
        }
    }

    function duty(uint32 day, bytes32 network, uint64 slot, bytes32 seed)
        external view returns (uint32[] memory indices, bytes memory keys, uint64[] memory weights)
    {
        Day storage d = _complete(day);
        indices = committee(network, slot, seed);
        keys = new bytes(128 * 125);
        weights = new uint64[](125);
        for (uint256 i; i < 125; ++i) {
            uint256 j = indices[i];
            address page = d.pages[j / PAGE];
            uint256 pos = 33 + STRIDE * (j % PAGE);
            assembly ("memory-safe") {
                extcodecopy(page, 0, pos, 9)
                mstore(add(add(weights, 32), shl(5, i)), mul(byte(8, mload(0)), shr(192, mload(0))))
                extcodecopy(page, add(add(keys, 32), shl(7, i)), add(pos, 9), 128)
            }
        }
    }
}
