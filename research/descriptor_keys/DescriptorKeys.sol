// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeDuty} from "../../test/r19/shs/NativeDuty.sol";
import {BlsWindow} from "../../test/r19/shs/BlsWindow.sol";

interface CompleteRoles {
    function descriptorTables() external view returns (bytes32, address[] memory);
    function prefix() external view returns (BlsWindow);
    function configPin() external view returns (bytes32);
    function roster() external view returns (bytes32);
    function network() external view returns (bytes32);
    function manifest() external view returns (bytes32);
}

/// Reconstruct public inputs only. No proof, signature or finality verification.
/// The caller authenticates the deployed code, both seeds, roots, source,
/// target and exact included indices from the staged signed frame.
contract DescriptorKeys {
    error BadRoles();
    error BadContext();
    error BadSigner();

    struct Context {
        uint64 slot;
        uint32 proposer;
        bytes32 proposalSeed;
        bytes32 voteSeed;
        bytes32 root;
        bytes32 parent;
        uint64 sourceEpoch;
        bytes32 source;
        bytes32 target;
    }

    bytes32 private constant TAG = keccak256("6529.Pilot.IndexedLeanXmssBatch.v1");
    address public immutable duties;
    uint32 public immutable count;
    BlsWindow private immutable prefix;
    bytes32 private immutable config;
    bytes32 private immutable network;
    bytes32 private immutable roster;

    constructor(address checker, uint32 size) {
        if (block.chainid != 31337 || (size != 1000 && size != 2000 && size != 4096)) revert BadRoles();
        duties = checker;
        count = size;
        CompleteRoles role = CompleteRoles(checker);
        prefix = role.prefix();
        config = role.configPin();
        network = role.network();
        roster = role.roster();
        (bytes32 list, uint256 n, uint64 w, uint64 x, uint64 f) = prefix.roster(20747);
        if (
            role.manifest() == 0 || list != roster || list != prefix.authorized(20747) || n != size || w == 0 || w != x
                || f != 0 || prefix.configPin() != config || prefix.network() != network
        ) revert BadRoles();
        (, address[] memory tables) = _tables();
        for (uint256 i; i < tables.length; ++i) {
            uint256 remaining = size - i * 100;
            if (tables[i].code.length != 1 + 184 * (remaining > 100 ? 100 : remaining)) revert BadRoles();
        }
    }

    function _tables() private view returns (bytes32 assignment, address[] memory tables) {
        if (block.chainid != 31337) revert BadRoles();
        (assignment, tables) = CompleteRoles(duties).descriptorTables();
        if (assignment == 0 || tables.length != (count + 99) / 100) revert BadRoles();
    }

    function openingHead(uint32 proposer) external view returns (bytes32 head) {
        if (proposer >= count) revert BadSigner();
        (, address[] memory tables) = _tables();
        address page = tables[proposer / 100];
        uint256 offset = 153 + 184 * uint256(proposer % 100);
        assembly ("memory-safe") {
            extcodecopy(page, 0, offset, 32)
            head := mload(0)
        }
    }

    /// Each immutable row matched its ordered native ID at enrollment.
    /// Append key[20:40], key[0:20], message40, leaf BE32 and 12 zero bytes.
    function _claim(
        bytes memory output,
        uint256 position,
        address[] memory tables,
        bytes32 grant,
        uint8 role,
        uint32 index,
        uint64 slot,
        bytes32 digest
    ) private view returns (bytes32 id) {
        address page = tables[index / 100];
        uint256 row = 1 + 184 * uint256(index % 100);
        assembly ("memory-safe") {
            extcodecopy(page, 0, row, 32)
            id := mload(0)
        }
        // The frame window bounds the duty to 311 through 320.
        // forge-lint: disable-next-line(unsafe-typecast)
        uint32 leaf = uint32(slot - 288);
        bytes memory message = NativeDuty.message(config, grant, role, slot, id, leaf, digest);
        uint256 key = row + 32 + 40 * uint256(role - 1);
        assembly ("memory-safe") {
            let dst := add(add(output, 96), mul(position, 96))
            extcodecopy(page, dst, add(key, 20), 20)
            extcodecopy(page, add(dst, 20), key, 20)
            mstore(add(dst, 64), shl(96, and(leaf, 0xffffffff)))
            mcopy(add(dst, 40), add(message, 32), 40)
        }
    }

    function _committee(Context calldata c, uint32[] calldata voters) private view {
        uint32[] memory selected = prefix.committeeAt(c.slot - 1, c.voteSeed);
        if (selected.length != count / 8 || voters.length + (c.slot == 312 ? 1 : 0) != selected.length) {
            revert BadSigner();
        }
        uint256[16] memory bits;
        uint32 lowest = count;
        for (uint256 i; i < selected.length; ++i) {
            uint32 index = selected[i];
            uint256 mask = uint256(1) << (index % 256);
            if (index >= count || bits[index / 256] & mask != 0) revert BadSigner();
            bits[index / 256] |= mask;
            if (index < lowest) lowest = index;
        }
        // The fixture deliberately omits the first eligible seat at duty 311.
        if (c.slot == 312 && voters[0] == lowest) revert BadSigner();
        for (uint256 i; i < voters.length; ++i) {
            uint32 index = voters[i];
            if (
                index >= count || (i != 0 && index <= voters[i - 1])
                    || bits[index / 256] & (uint256(1) << (index % 256)) == 0
            ) revert BadSigner();
        }
    }

    function frame(Context calldata c, uint32[] calldata voters)
        external
        view
        returns (bytes32 digest, uint64 totalWeight)
    {
        if (
            c.slot < 312 || c.slot > 320 || c.proposer >= count || c.parent == 0 || c.root == 0
                || c.sourceEpoch >= (c.slot - 1) / 8 || c.source == 0 || c.target == 0 || c.proposalSeed == 0
                || c.voteSeed == 0 || (c.slot % 8 != 0 && c.voteSeed != c.proposalSeed)
        ) revert BadContext();
        _committee(c, voters);
        (bytes32 grant, address[] memory tables) = _tables();
        uint256 n = voters.length + 2;
        bytes memory output = new bytes(64 + 96 * n);
        bytes32 tag = TAG;
        assembly ("memory-safe") {
            mstore(add(output, 32), tag)
            mstore(add(output, 64), n)
        }
        bytes32 primary = prefix.proposerAt(c.slot, c.proposalSeed, c.proposer);
        bytes32 proposal = keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), network, c.slot, c.root));
        if (_claim(output, 0, tables, grant, 2, c.proposer, c.slot, proposal) != primary) revert BadSigner();
        bytes32 randao = keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), network, c.slot / 8));
        _claim(output, 1, tables, grant, 3, c.proposer, c.slot, randao);
        uint64 duty = c.slot - 1;
        bytes32 vote = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"),
                network,
                duty,
                c.parent,
                c.sourceEpoch,
                c.source,
                duty / 8,
                c.target,
                roster
            )
        );
        for (uint256 i; i < voters.length; ++i) {
            _claim(output, 2 + i, tables, grant, 1, voters[i], duty, vote);
            uint64 weight = prefix.activeWeight(20747, voters[i]);
            if (weight == 0) revert BadSigner();
            totalWeight += weight;
        }
        digest = keccak256(output);
    }
}
