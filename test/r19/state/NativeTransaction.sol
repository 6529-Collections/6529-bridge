// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";
import {FinalizedState, IStateBridge} from "./IStateBridge.sol";
import {NativeHistory} from "./NativeHistory.sol";

/// @notice Validator TransactionProof v1 against an independently authenticated E.
/// @dev Uses a caller-supplied native transaction ID and zero-based ordinal. It
/// proves membership, without decoding SignedTx or running native admission.
library NativeTransaction {
    struct Outcome {
        uint64 height;
        bytes32 blockRoot;
        bytes32 signaturesHash;
        bool hasResult;
        uint16 code;
        uint32 detail;
        uint128 feePaid;
        uint64 ruUsed;
    }

    error BadHeader();
    error BadOpening();
    error WrongBody();
    error WrongResult();

    /// A kind-2 proof has no execution result. Even kind 3 with code 0 establishes
    /// only the recorded execution outcome. Settlement requires separate evidence.
    function verify(
        FinalizedState memory e,
        StateFields memory state,
        bytes calldata ancestry,
        bytes calldata header,
        uint32 index,
        bytes32 id,
        bytes calldata opening
    ) internal pure returns (Outcome memory result) {
        FinalizedState memory blockClaim = _header(header);
        NativeHistory.verify(blockClaim, e, state, ancestry);
        result.height = blockClaim.height;
        result.blockRoot = blockClaim.blockRoot;

        if (opening.length < 42 || opening[0] != 0x01 || (opening[1] != 0x02 && opening[1] != 0x03)) {
            revert BadOpening();
        }
        uint32 count = uint32(bytes4(opening[2:]));
        if (count == 0 || count > type(uint16).max || index >= count) revert BadOpening();
        result.signaturesHash = bytes32(opening[6:]);
        bytes32 item = keccak256(abi.encode(keccak256("6529.TxLeaf.v1"), id, result.signaturesHash));
        (bytes32[] memory path, uint256 pos) = _path(opening, 38, 16);
        bytes32 section = NativeHistory.openList(keccak256("6529.BodySection.v1"), item, index, count, path);
        if (pos + 2 > opening.length) revert BadOpening();
        uint8 ordinal = uint8(opening[pos]);
        uint8 sections = uint8(opening[pos + 1]);
        (path, pos) = _path(opening, pos + 2, 8);
        bytes32 sectionLeaf = keccak256(abi.encode(keccak256("6529.BodySectionLeaf.v1"), uint16(6), section));
        if (
            NativeHistory.openList(keccak256("6529.BodyRoot.v1"), sectionLeaf, ordinal, sections, path)
                != bytes32(header[248:])
        ) {
            revert WrongBody();
        }

        if (opening[1] == 0x03) {
            if (pos + 30 > opening.length) revert BadOpening();
            result.hasResult = true;
            result.code = uint16(bytes2(opening[pos:]));
            result.detail = uint32(bytes4(opening[pos + 2:]));
            result.feePaid = uint128(bytes16(opening[pos + 6:]));
            result.ruUsed = uint64(bytes8(opening[pos + 22:]));
            (path, pos) = _path(opening, pos + 30, 16);
            bytes32 row = keccak256(
                abi.encode(keccak256("6529.TxResult.v1"), id, result.code, result.detail, result.feePaid, result.ruUsed)
            );
            if (
                NativeHistory.openList(keccak256("6529.TxResults.v1"), row, index, count, path) != bytes32(header[280:])
            ) {
                revert WrongResult();
            }
        }
        if (pos != opening.length) revert BadOpening();
    }

    function _path(bytes calldata data, uint256 pos, uint256 limit)
        private
        pure
        returns (bytes32[] memory path, uint256 next)
    {
        if (pos >= data.length) revert BadOpening();
        uint256 n = uint8(data[pos++]);
        next = pos + 32 * n;
        if (n > limit || next > data.length) revert BadOpening();
        path = new bytes32[](n);
        for (uint256 i; i < n; ++i) {
            path[i] = bytes32(data[pos + 32 * i:]);
        }
    }

    /// The block root excludes the 96-byte proposal signature. Its authority
    /// comes from E and the ancestry proof. The signature is not verified here.
    function _header(bytes calldata h) private pure returns (FinalizedState memory claim) {
        if (
            h.length < 418 || h.length > 618 || bytes4(h) != 0x41010001
                || h.length != 418 + 25 * uint256(uint32(bytes4(h[318:]))) || uint16(bytes2(h[316:])) != 1
        ) revert BadHeader();
        claim.network = bytes32(h[4:]);
        claim.height = uint64(bytes8(h[48:]));
        if (claim.height == 0) revert BadHeader();
        bytes32 fields = keccak256(
            abi.encode(
                keccak256("6529.BlockHeaderFields.v1"),
                claim.network,
                uint32(bytes4(h[36:])),
                uint64(bytes8(h[40:])),
                claim.height,
                bytes32(h[56:]),
                bytes32(h[88:]),
                keccak256(h[120:216]),
                bytes32(h[248:]),
                bytes32(h[280:]),
                uint32(bytes4(h[312:])),
                uint16(1),
                keccak256(h[318:h.length - 96])
            )
        );
        claim.blockRoot = keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), bytes32(h[216:]), fields));
    }
}

contract NativeTransactionReader {
    IStateBridge public immutable bridge;
    bytes32 public immutable bootstrap;
    error WrongBootstrap();

    constructor(IStateBridge source, bytes32 pin) {
        if (pin == 0 || source.bootstrap() != pin) revert WrongBootstrap();
        bridge = source;
        bootstrap = pin;
    }

    /// Callers requiring successful execution must check hasResult and code.
    function transaction(
        StateFields calldata state,
        bytes calldata ancestry,
        bytes calldata header,
        uint32 index,
        bytes32 id,
        bytes calldata opening
    ) external view returns (NativeTransaction.Outcome memory) {
        if (bridge.bootstrap() != bootstrap) revert WrongBootstrap();
        return NativeTransaction.verify(bridge.latest(), state, ancestry, header, index, id, opening);
    }
}
