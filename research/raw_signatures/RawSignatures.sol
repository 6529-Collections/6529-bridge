// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeShs} from "../../test/r19/shs/NativeShs.sol";

/// @notice Cost-only replay of public two-bit scale fixtures on local chain 31337.
/// @dev The sender supplies public keys. The offline harness checks the fixture and
/// the permutation. This contract has no roster authority, quorum or bridge state.
contract RawSignatures {
    error BadGroup();
    error BadRow();
    error BadDuty();
    error Rejected();

    uint256 private constant WIDTH = 2389;
    uint256 private constant MAX_ROWS = 53;
    NativeShs public immutable native;

    constructor(bytes memory creation) {
        native = new NativeShs(creation);
    }

    /// @dev One group stays inside one synthetic slot. The first row offset counts
    /// from that slot's first vote. The two additional rows are proposal and RANDAO.
    function verify(uint32 size, uint64 slot, uint32 offset, bytes calldata rows)
        external
        view
        returns (uint256 count, bytes32 groupDigest, uint256 executionGas)
    {
        uint256 start = gasleft();
        if (size < 8 || size > 13796 || slot < 8 || slot >= 16) revert BadGroup();
        count = rows.length / WIDTH;
        if (count == 0 || count > MAX_ROWS || rows.length != count * WIDTH) revert BadGroup();
        uint256 votes = (size * (slot - 7)) / 8 - (size * (slot - 8)) / 8;
        if (offset + count > votes + 2) revert BadGroup();

        bytes32 config = keccak256(abi.encode(keccak256("6529.ScaleConfig.v1"), size, uint256(2)));
        bytes32 grant = keccak256(abi.encode(keccak256("6529.ScaleGrant.v1"), config));
        uint32 leaf = uint32((slot - 8) % 4);
        for (uint256 i; i < count; ++i) {
            bytes calldata row = rows[i * WIDTH:(i + 1) * WIDTH];
            uint256 position = offset + i;
            uint256 role = position < votes ? 1 : 2 + position - votes;
            uint32 index = uint32(bytes4(row[9:13]));
            if (uint8(row[0]) != role || uint64(bytes8(row[1:9])) != slot || index >= size) revert BadRow();
            bytes32 id = keccak256(abi.encode(keccak256("6529.ScaleId.v1"), config, index));
            if (bytes32(row[13:45]) != id) revert BadRow();
            bytes32 payload = keccak256(abi.encode(keccak256("6529.ScalePayload.v1"), id, slot, role));
            bytes32 bound =
                keccak256(abi.encode(keccak256("6529.NativeDuty.v1"), config, grant, role, slot, id, leaf, payload));
            if (bytes8(row[85:93]) != bytes8("6529SHS1") || bytes32(row[93:125]) != bound) revert BadDuty();
            if (!native.verify(row[45:85], row[85:125], leaf, row[125:])) revert Rejected();
        }
        groupDigest = keccak256(rows);
        executionGas = start - gasleft();
    }
}
