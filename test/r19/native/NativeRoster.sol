// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointBls} from "../CheckpointBls.sol";

/// Validator devnet rules 1–18. The caller authenticates each day's root,
/// selects the day and rule at the slot, and supplies the native seed mix.
/// Key possession and the computation of weights remain native responsibilities.
library NativeRoster {
    error WrongRoster();
    error WrongProposer();

    // Local resource bound. Eight slots and committeeCap 200 give one
    // committee per slot at every supported size, including empty slices.
    uint256 internal constant MAX_KEYS = 32;

    struct Entry {
        bytes32 account;
        bool active;
        bool first;
        bytes32 keyId;
        bytes pubkey;
        bytes uncompressed;
        uint64 weight;
    }

    struct Day {
        bytes32 root;
        uint64 w;
        uint64 x;
        uint64 f;
        uint64[] weights;
        bool[] active;
        bytes32[] accounts;
        bytes32 announcedBy;
        bytes32[] ids;
        mapping(bytes32 => bytes) keys;
        bool[] first;
        uint256 accountOrder;
    }

    /// Open the supplied root once, retaining validated G1 points in the
    /// padded representation used by the Prague precompiles.
    function install(Day storage d, uint32 day, bytes32 trustedRoot, Entry[] calldata entries) internal {
        uint256 n = entries.length;
        if (n == 0 || n > MAX_KEYS || trustedRoot == 0 || d.ids.length != 0 || (d.root != 0 && d.root != trustedRoot)) {
            revert WrongRoster();
        }

        bytes32[] memory hashes = new bytes32[](n);
        uint64[] memory sums = new uint64[](n);
        for (uint256 i; i < n; ++i) {
            Entry calldata e = entries[i];
            if (
                (e.first && e.active) || (i != 0 && entries[i - 1].keyId >= e.keyId)
                    || keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(e.pubkey))) != e.keyId
            ) revert WrongRoster();

            hashes[i] = keccak256(
                abi.encode(keccak256("6529.ChainRosterLeaf.v1"), e.keyId, e.account, e.weight, e.first, e.active)
            );
            sums[i] = e.weight;
            if (e.active) d.x += e.weight;
            if (e.first) d.f += e.weight;
            d.weights.push(e.weight);
            d.accounts.push(e.account);
            d.active.push(e.active);
            d.first.push(e.first);
            d.ids.push(e.keyId);
            d.keys[e.keyId] = CheckpointBls.key(e.pubkey, e.uncompressed);
        }

        // LT-sum carries the odd last node to the next level unchanged.
        while (n > 1) {
            for (uint256 i; i < n; i += 2) {
                if (i + 1 == n) {
                    hashes[i / 2] = hashes[i];
                    sums[i / 2] = sums[i];
                } else {
                    hashes[i / 2] = keccak256(
                        abi.encode(keccak256("6529.MerkleSumNode.v1"), hashes[i], sums[i], hashes[i + 1], sums[i + 1])
                    );
                    sums[i / 2] = sums[i] + sums[i + 1];
                }
            }
            n = (n + 1) / 2;
        }
        d.w = sums[0];
        if (
            d.w == 0
                || keccak256(
                        abi.encode(keccak256("6529.ChainRosterRoot.v1"), day, entries.length, hashes[0], d.w, d.x, d.f)
                    ) != trustedRoot
        ) revert WrongRoster();
        d.root = trustedRoot;
        d.accountOrder = byAccount(entries);
    }

    // Stable insertion sort preserves ascending keyId within each account.
    // Store one byte per position, starting with the least significant byte.
    function byAccount(Entry[] calldata entries) private pure returns (uint256 packed) {
        uint256[] memory order = new uint256[](entries.length);
        for (uint256 i; i < entries.length; ++i) {
            uint256 j = i;
            while (j != 0 && entries[order[j - 1]].account > entries[i].account) {
                order[j] = order[j - 1];
                --j;
            }
            order[j] = i;
        }
        for (uint256 i; i < order.length; ++i) {
            packed |= order[i] << (8 * i);
        }
    }

    /// Native EpochDraw::due. Shuffle all indices, regardless of activity.
    function committee(Day storage d, bytes32 network, uint64 slot, bytes32 seedMix)
        internal
        view
        returns (uint32[] memory indices)
    {
        uint256 n = d.ids.length;
        if (n == 0) revert WrongRoster();
        if (slot == 0) return new uint32[](0);
        uint256 start = n * (slot % 8) / 8;
        uint256 end = n * (slot % 8 + 1) / 8;
        indices = new uint32[](end - start);
        if (start == end) return indices;

        bytes32 seed = keccak256(abi.encode(keccak256("6529.ChainCommittees.v1"), network, slot / 8, seedMix));
        uint32[] memory perm = new uint32[](n);
        for (uint32 i; i < n; ++i) {
            perm[i] = i;
        }
        uint256 h;
        for (uint256 i = n - 1; i > 0; --i) {
            uint256 m = n - 1 - i;
            if (m % 4 == 0) h = uint256(keccak256(abi.encode(keccak256("6529.ChainShuffle.v1"), seed, m / 4)));
            uint256 j = uint64(h >> (192 - 64 * (m % 4))) % (i + 1);
            (perm[i], perm[j]) = (perm[j], perm[i]);
        }
        for (uint256 i = start; i < end; ++i) {
            indices[i - start] = perm[i];
        }
    }

    // Participation follows the key ID across changes of roster or index.
    // Inclusion I = 2, proposer window P = 4, hence [e-7, e-4].
    function window(Day storage d, uint64 epoch, mapping(uint64 => mapping(bytes32 => bool)) storage seen)
        private
        view
        returns (uint256 mask, uint64 weight)
    {
        for (uint256 i; i < d.ids.length; ++i) {
            bytes32 id = d.ids[i];
            for (uint64 v = epoch - 7; v <= epoch - 4; ++v) {
                if (seen[v][id]) {
                    mask |= 1 << i;
                    weight += d.weights[i];
                    break;
                }
            }
        }
    }

    function pick(Day storage d, uint256 mask, uint256 r, bool rosterSlot) internal view returns (uint256) {
        uint256 order = rosterSlot ? d.accountOrder : 0;
        for (uint256 j; j < d.ids.length; ++j) {
            uint256 i = rosterSlot ? uint8(order >> (j * 8)) : j;
            if (mask & (1 << i) == 0) continue;
            uint64 weight = d.weights[i];
            if (r < weight) return i;
            r -= weight;
        }
        revert WrongProposer();
    }

    /// Native draw and backup. The caller checks rank and timing.
    function proposer(
        Day storage d,
        bytes32 network,
        uint64 slot,
        bytes32 seedMix,
        bytes32 id,
        mapping(uint64 => mapping(bytes32 => bool)) storage seen,
        uint32 version,
        uint64 oldestEpoch
    ) internal view returns (bool backup) {
        if (slot == 0 || version == 0 || version > 18 || d.w == 0) revert WrongProposer();
        uint64 epoch = slot / 8;
        uint256 mask;
        uint64 weight;
        // A rule change can lengthen the window. Its entire range
        // must still be available under the prior retention rules.
        if (version >= 3 && epoch >= 7 && epoch - 7 >= oldestEpoch) (mask, weight) = window(d, epoch, seen);
        bool rosterSlot = version >= 3 && epoch % 4 == 0 && slot % 8 == (version == 3 ? 0 : 1);
        uint256 primary;
        if (rosterSlot) {
            bytes32 offset = keccak256(abi.encode(keccak256("6529.ChainRosterSlot.v1"), network));
            // Native x_k wraps modulo 2^64 before scaling by W.
            uint64 x = uint64(uint256(epoch / 4) * 0x9e3779b97f4a7c15 + uint64(bytes8(offset)));
            primary = pick(d, type(uint256).max, uint256(d.w) * x >> 64, true);
        } else {
            uint256 h = uint256(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, slot, seedMix)));
            primary = weight > d.w / 2 ? pick(d, mask, h % weight, false) : pick(d, type(uint256).max, h % d.w, false);
        }
        if (d.ids[primary] == id) return false;
        if (version < 4 || slot % 8 == 0) revert WrongProposer();

        // Backup uses every seen key even below the half floor. Exclude
        // every key of the primary's account, including its other slices.
        if (mask == 0) {
            mask = type(uint256).max;
            weight = d.w;
        }
        bytes32 account = d.accounts[primary];
        for (uint256 i; i < d.ids.length; ++i) {
            if (mask & (1 << i) != 0 && d.accounts[i] == account) {
                mask &= ~(1 << i);
                weight -= d.weights[i];
            }
        }
        if (weight == 0) revert WrongProposer();
        uint256 b = uint256(keccak256(abi.encode(keccak256("6529.ChainBackupProposer.v1"), network, slot, seedMix)));
        if (d.ids[pick(d, mask, b % weight, false)] != id) revert WrongProposer();
        return true;
    }
}
