// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IPairPlan, IIdentityBook} from "./PairWeights.sol";
import {R20Page} from "../r20_weights/R20Weights.sol";
import {CheckpointBls} from "../../test/r19/CheckpointBls.sol";

/// First or changed identity list, opened against either side of an accepted
/// handover. Anyone can continue at the next 128-entry boundary.
contract PairBook is IIdentityBook {
    error WrongOrigin();
    error BadPage();
    error BadEntry();
    error WrongRoster();
    error Incomplete();

    uint256 private constant WIDTH = 128;

    struct List {
        bytes32 root;
        bytes32 digest;
        bytes32 last;
        uint32 count;
        uint32 next;
        uint64 w;
        uint64 x;
        uint64 f;
        address[32] pages;
    }

    IPairPlan public immutable plan;
    bytes32 public immutable bootstrap;
    bytes32 public immutable planCode;
    mapping(uint32 => List) private lists;
    event Verified(uint32 indexed day, bytes32 indexed root, bytes32 indexed identitiesHash, uint32 count);

    constructor(IPairPlan p, bytes32 pin, bytes32 code) {
        plan = p;
        bootstrap = pin;
        planCode = code;
        _check();
    }

    function _check() private view {
        if (
            block.chainid != 31337 || address(plan).code.length == 0 || address(plan).codehash != planCode
                || bootstrap == 0 || plan.bootstrap() != bootstrap || plan.schema() != 0x0c290002
        ) revert WrongOrigin();
    }

    function progress(uint32 day) external view returns (uint32) {
        return lists[day].next;
    }

    function identities(uint32 day) external view returns (bytes32, bytes32, uint32) {
        List storage d = lists[day];
        if (d.digest == 0) revert Incomplete();
        return (d.root, d.digest, d.count);
    }

    function pairAt(uint32 day, uint32 index) external view returns (bytes32 keyId, bytes32 account) {
        List storage d = lists[day];
        if (d.digest == 0 || index >= d.count) revert Incomplete();
        address page = d.pages[index / WIDTH];
        uint256 pos = 1 + (index % WIDTH) * 80;
        bytes32 keyHash;
        assembly ("memory-safe") {
            extcodecopy(page, 0, pos, 48)
            keyHash := keccak256(0, 48)
            extcodecopy(page, 0, add(pos, 48), 32)
            account := mload(0)
        }
        keyId = keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keyHash));
    }

    function _parent(bytes32 a, uint64 x, bytes32 b, uint64 y) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.MerkleSumNode.v1"), a, x, b, y));
    }

    /// Native LT-sum carries an odd last node. Above this page, consume only
    /// existing siblings. The first 16 bytes hold X and F from the same root.
    function _verify(
        List storage d,
        uint32 day,
        uint32 offset,
        bytes32[] memory nodes,
        uint64[] memory sums,
        bytes calldata proof
    ) private view returns (uint64 w, uint64 x, uint64 f) {
        if (proof.length < 16) revert BadPage();
        for (uint256 n = nodes.length; n > 1; n = (n + 1) / 2) {
            for (uint256 i; i < n; i += 2) {
                if (i + 1 == n) {
                    nodes[i / 2] = nodes[i];
                    sums[i / 2] = sums[i];
                } else {
                    nodes[i / 2] = _parent(nodes[i], sums[i], nodes[i + 1], sums[i + 1]);
                    sums[i / 2] = sums[i] + sums[i + 1];
                }
            }
        }
        bytes32 top = nodes[0];
        w = sums[0];
        x = uint64(bytes8(proof));
        f = uint64(bytes8(proof[8:]));
        uint256 pos = 16;
        uint256 page = offset / WIDTH;
        for (uint256 n = (d.count + WIDTH - 1) / WIDTH; n > 1; n = (n + 1) / 2) {
            if ((page ^ 1) < n) {
                if (proof.length < pos + 40) revert BadPage();
                bytes32 sibling = bytes32(proof[pos:]);
                uint64 weight = uint64(bytes8(proof[pos + 32:]));
                top = page % 2 == 0 ? _parent(top, w, sibling, weight) : _parent(sibling, weight, top, w);
                w += weight;
                pos += 40;
            }
            page >>= 1;
        }
        if (pos != proof.length) revert BadPage();
        if (
            w == 0 || uint256(x) + f > w
                || d.root != keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"), day, d.count, top, w, x, f))
        ) {
            revert WrongRoster();
        }
    }

    function _hash(List storage d) private view returns (bytes32) {
        bytes memory ordered = new bytes(80 * d.count);
        for (uint256 j; j < d.count; j += WIDTH) {
            address page = d.pages[j / WIDTH];
            uint256 len = page.code.length - 1;
            assembly ("memory-safe") { extcodecopy(page, add(add(ordered, 32), mul(j, 80)), 1, len) }
        }
        return keccak256(ordered);
    }

    /// Each row is a native 122-byte public entry and a 96-byte affine witness.
    function append(
        uint32 planDay,
        bool current,
        uint32 offset,
        uint32 count,
        bytes calldata data,
        bytes calldata proof
    ) external {
        _check();
        if (planDay == 0 || count == 0 || count > 4096 || offset >= count || offset % WIDTH != 0) revert BadPage();
        (bytes32 prior, bytes32 next) = plan.pairRoots(planDay);
        uint32 day = current ? planDay : planDay - 1;
        bytes32 root = current ? next : prior;
        List storage d = lists[day];
        uint256 n = count - offset < WIDTH ? count - offset : WIDTH;
        if (root == 0 || d.next != offset || data.length != n * 218) revert BadPage();
        if (offset == 0) {
            d.root = root;
            d.count = count;
        } else if (d.root != root || d.count != count) {
            revert WrongRoster();
        }
        bytes32[] memory nodes = new bytes32[](n);
        uint64[] memory sums = new uint64[](n);
        bytes memory payload = new bytes(1 + 80 * n);
        bytes32 last = d.last;
        uint64 active;
        uint64 first;
        for (uint256 i; i < n; ++i) {
            uint256 p = i * 218;
            bytes32 id = bytes32(data[p:]);
            bytes calldata compressed = data[p + 32:p + 80];
            bytes32 account = bytes32(data[p + 80:]);
            uint64 weight = uint64(bytes8(data[p + 112:]));
            uint256 a = uint8(data[p + 120]);
            uint256 b = uint8(data[p + 121]);
            if (
                (offset + i != 0 && id <= last) || a + b > 1
                    || id != keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(compressed)))
            ) {
                revert BadEntry();
            }
            CheckpointBls.key(compressed, data[p + 122:p + 218]);
            nodes[i] = keccak256(abi.encode(keccak256("6529.ChainRosterLeaf.v1"), id, account, weight, a, b));
            sums[i] = weight;
            if (a == 1) first += weight;
            if (b == 1) active += weight;
            last = id;
            assembly ("memory-safe") {
                calldatacopy(add(add(payload, 33), mul(i, 80)), add(add(data.offset, p), 32), 80)
            }
        }
        (uint64 w, uint64 x, uint64 f) = _verify(d, day, offset, nodes, sums, proof);
        address page = address(new R20Page(payload));
        if (page.code.length != payload.length || page.codehash != keccak256(payload)) revert BadPage();
        d.pages[offset / WIDTH] = page;
        d.last = last;
        d.next = offset + uint32(n);
        d.w += sums[0];
        d.x += active;
        d.f += first;
        if (d.next == count) {
            if (d.w != w || d.x != x || d.f != f) revert WrongRoster();
            d.digest = _hash(d);
            if (d.digest == 0) revert WrongRoster();
            emit Verified(day, root, d.digest, count);
        }
    }
}
