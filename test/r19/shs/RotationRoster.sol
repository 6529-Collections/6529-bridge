// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeFfg} from "../native/NativeFfg.sol";
import {NativeRoster} from "../native/NativeRoster.sol";

/// @notice Public list cache for the two-day native rotation rehearsal.
/// @dev A cached list establishes neither authority nor possession of a key.
/// The consumer supplies a root authenticated for the given day, the network,
/// the native seed mix and the participation mask from its accepted history.
contract RotationRoster {
    using NativeRoster for NativeRoster.Day;

    error WrongList();
    error UnknownList();
    error WrongDuty();

    event Cached(bytes32 indexed root, uint32 indexed day, uint32 count);

    struct CachedList {
        uint32 day;
        bytes32 encoding;
        NativeRoster.Day roster;
    }

    mapping(bytes32 => CachedList) private lists;

    /// Any caller can open a list or repeat the identical opening.
    function install(uint32 day, bytes32 root, NativeRoster.Entry[] calldata entries) external {
        if ((day != 20747 && day != 20748) || entries.length == 0 || entries.length > 8) revert WrongList();
        CachedList storage list = lists[root];
        bytes32 encoding = keccak256(abi.encode(entries));
        if (list.day != 0) {
            if (list.day != day || list.encoding != encoding) revert WrongList();
            return;
        }
        list.roster.install(day, root, entries);
        list.day = day;
        list.encoding = encoding;
        emit Cached(root, day, uint32(entries.length));
    }

    function dayOf(bytes32 root) public view returns (uint32 day) {
        day = lists[root].day;
        if (day == 0) revert UnknownList();
    }

    function _roster(bytes32 root) private view returns (NativeRoster.Day storage d) {
        d = lists[root].roster;
        if (d.root == 0) revert UnknownList();
    }

    function ids(bytes32 root) external view returns (bytes32[] memory) {
        return _roster(root).ids;
    }

    /// NativeRoster orders indices by account, then key ID, one byte per index.
    function accountCount(bytes32 root) external view returns (uint32 count) {
        NativeRoster.Day storage d = _roster(root);
        uint256 order = d.accountOrder;
        bytes32 previous;
        for (uint256 i; i < d.ids.length; ++i) {
            bytes32 account = d.accounts[uint8(order >> (8 * i))];
            if (i == 0 || account != previous) ++count;
            previous = account;
        }
    }

    function weights(bytes32 root) external view returns (NativeFfg.Weights memory) {
        NativeRoster.Day storage d = _roster(root);
        return NativeFfg.Weights(d.w, d.x, d.f, true);
    }

    function activeWeight(bytes32 root, uint32 index) external view returns (uint64) {
        NativeRoster.Day storage d = _roster(root);
        if (index >= d.ids.length) revert WrongDuty();
        return d.active[index] ? d.weights[index] : 0;
    }

    function _duty(bytes32 root, bytes32 network, uint64 slot, bytes32 seed)
        private
        view
        returns (NativeRoster.Day storage)
    {
        if (network == 0 || seed == 0 || dayOf(root) != 20746 + slot / 288) revert WrongDuty();
        return lists[root].roster;
    }

    function committeeAt(bytes32 root, bytes32 network, uint64 slot, bytes32 seed)
        external
        view
        returns (uint32[] memory)
    {
        return _duty(root, network, slot, seed).committee(network, slot, seed);
    }

    /// Only primary makers are scheduled. A mask bit names a key in this
    /// list that voted at least once in epochs [e-7, e-4], by key ID.
    function proposerAt(bytes32 root, bytes32 network, uint64 slot, bytes32 seed, uint32 index, uint32 eligibleMask)
        external
        view
        returns (bytes32)
    {
        NativeRoster.Day storage d = _duty(root, network, slot, seed);
        uint256 n = d.ids.length;
        // The Rule 2 retention floor reached 70. The first complete Rule 3
        // window is [70,73] at epoch 77, even though Rule 3 starts at 72.
        if (index >= n || eligibleMask >> n != 0 || (slot < 616 && eligibleMask != 0)) revert WrongDuty();
        uint256 selected;
        if (slot >= 576 && slot % 32 == 0) {
            // Every fourth epoch's first slot uses all keys in account order.
            bytes32 offset = keccak256(abi.encode(keccak256("6529.ChainRosterSlot.v1"), network));
            uint64 x = uint64(uint256(slot / 32) * 0x9e3779b97f4a7c15 + uint64(bytes8(offset)));
            selected = d.pick(type(uint256).max, uint256(d.w) * x >> 64, true);
        } else {
            uint64 total;
            for (uint256 i; i < n; ++i) {
                if (eligibleMask & (1 << i) != 0) total += d.weights[i];
            }
            uint256 h = uint256(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, slot, seed)));
            selected =
                total > d.w / 2 ? d.pick(eligibleMask, h % total, false) : d.pick(type(uint256).max, h % d.w, false);
        }
        if (selected != index) revert WrongDuty();
        return d.ids[index];
    }
}
