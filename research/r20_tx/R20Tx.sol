// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// @notice Transaction body commitments for the isolated NETWORK outbound trial.
/// @dev The native executor checks wallet signatures, voting authority, timing,
/// fees and results. This library reconstructs a TXS leaf. Neither a proposal
/// nor an execute transaction establishes dispatch without finalized state.
library R20Tx {
    error UnsupportedTransaction();
    error InvalidTransaction();

    bytes32 private constant NETWORK = keccak256(abi.encode(keccak256("6529.SystemAccount.v1"), keccak256("NETWORK")));
    string private constant HEADER = "TxHeader(uint32 ruleVersion,bytes32 principal,uint8 keyType,bytes32 keyId,bytes32 authRef,"
        "uint32 nonceLane,uint64 nonce,uint64 notBefore,uint64 expiresAt,uint64 ethRefNumber,"
        "bytes32 ethRefHash,uint8 feeMode,bytes32 sponsorRef,uint128 maxFee,uint64 maxWork,uint128 tipPerRU)";
    string private constant AUTHORIZE = "OutboundAuthorizeBody(uint64 destinationChainId,address receiver,"
        "bytes32 actionType,bytes32 payloadHash,uint64 validFromMs,uint64 validUntilMs)";
    string private constant CREATE = "ProposalCreate2OutboundBody(bytes32 account,uint64 expiresAt,uint16 opType,"
        "uint16 opVersion,OutboundAuthorizeBody action,uint32[] creatorIndices)";
    string private constant ENTRY =
        "ApprovalEntry(uint8 form,bytes32 account,uint32[] indices,bytes proof,bytes[] coProofs)";
    string private constant APPROVE = "ProposalApprove2Body(bytes32 proposalId,ApprovalEntry[] entries)";
    string private constant EXECUTE = "ProposalExecute2Body(bytes32 proposalId)";

    // EIP-712 places the primary declaration first and orders all dependencies by name.
    bytes32 private constant CREATE_TYPE = keccak256(
        abi.encodePacked(
            "ProposalCreate2Outbound(TxHeader header,ProposalCreate2OutboundBody body)", AUTHORIZE, CREATE, HEADER
        )
    );
    bytes32 private constant APPROVE_TYPE = keccak256(
        abi.encodePacked("ProposalApprove2(TxHeader header,ProposalApprove2Body body)", ENTRY, APPROVE, HEADER)
    );
    bytes32 private constant EXECUTE_TYPE =
        keccak256(abi.encodePacked("ProposalExecute2(TxHeader header,ProposalExecute2Body body)", EXECUTE, HEADER));

    /// The outer envelope is one direct wallet with no optional references.
    /// Both the id and the complete CE signature list must match the raw item.
    function leaf(bytes calldata raw, uint32 version, bytes32 network, bytes32 id, bytes calldata signatures)
        internal
        pure
        returns (bytes32)
    {
        if (
            version != 20 || network == 0 || raw.length < 292 || bytes4(raw) != 0x40010001
                || bytes32(raw[4:]) != network || uint32(bytes4(raw[36:])) != version || raw[72] != 0x01
                || raw[105] != 0 || raw[134] != 0 || raw[136] != 0
        ) revert UnsupportedTransaction();

        bytes calldata tail = raw[raw.length - 79:];
        bytes32 signaturesHash = keccak256(tail);
        if (
            signatures.length != 79 || bytes10(tail) != 0x00000001000100000041 || bytes4(tail[75:]) != 0
                || signaturesHash != keccak256(signatures)
        ) revert InvalidTransaction();

        bytes4 op = bytes4(raw[177:181]);
        bytes calldata body = raw[181:raw.length - 79];
        bytes32 primary;
        bytes32 payload;
        if (op == 0x01080002) {
            primary = CREATE_TYPE;
            payload = _create(body);
        } else if (op == 0x01090002) {
            primary = APPROVE_TYPE;
            payload = _approve(body);
        } else if (op == 0x010c0002) {
            if (body.length != 32 || bytes32(body) == 0) revert InvalidTransaction();
            primary = EXECUTE_TYPE;
            payload = keccak256(abi.encode(keccak256(bytes(EXECUTE)), bytes32(body)));
        } else {
            revert UnsupportedTransaction();
        }
        bytes32 domain = keccak256(
            abi.encode(
                keccak256("EIP712Domain(string name,string version,bytes32 salt)"),
                keccak256("6529 Network"),
                keccak256("1"),
                network
            )
        );
        bytes32 message = keccak256(abi.encode(primary, _header(raw, version), payload));
        bytes32 computed = keccak256(abi.encodePacked(hex"1901", domain, message));
        if (computed != id) revert InvalidTransaction();
        return keccak256(abi.encode(keccak256("6529.TxLeaf.v1"), computed, signaturesHash));
    }

    function _header(bytes calldata raw, uint32 version) private pure returns (bytes32) {
        return keccak256(
            abi.encode(
                keccak256(bytes(HEADER)),
                version,
                bytes32(raw[40:]),
                uint8(1),
                bytes32(raw[73:]),
                bytes32(0),
                uint32(bytes4(raw[106:])),
                uint64(bytes8(raw[110:])),
                uint64(bytes8(raw[118:])),
                uint64(bytes8(raw[126:])),
                uint64(0),
                bytes32(0),
                uint8(raw[135]),
                bytes32(0),
                uint128(bytes16(raw[137:])),
                uint64(bytes8(raw[153:])),
                uint128(bytes16(raw[161:]))
            )
        );
    }

    // Only this nested action is in the trial. Destination policy is checked
    // against the executed record by the pinned receiver.
    function _create(bytes calldata b) private pure returns (bytes32) {
        if (b.length < 160 || bytes32(b) != NETWORK || bytes4(b[40:44]) != 0x0d200001) {
            revert UnsupportedTransaction();
        }
        uint64 chain = uint64(bytes8(b[44:]));
        address receiver = address(bytes20(b[52:]));
        bytes32 actionType = bytes32(b[72:]);
        bytes32 payloadHash = bytes32(b[104:]);
        uint64 validFrom = uint64(bytes8(b[136:]));
        uint64 validUntil = uint64(bytes8(b[144:]));
        if (chain == 0 || receiver == address(0) || actionType == 0 || payloadHash == 0 || validFrom >= validUntil) {
            revert InvalidTransaction();
        }
        bytes32 action = keccak256(
            abi.encode(keccak256(bytes(AUTHORIZE)), chain, receiver, actionType, payloadHash, validFrom, validUntil)
        );
        (bytes32 creators, uint256 count) = _indices(b, 152);
        if (b.length != 156 + 4 * count) revert InvalidTransaction();
        return keccak256(
            abi.encode(
                keccak256(abi.encodePacked(CREATE, AUTHORIZE)),
                NETWORK,
                uint64(bytes8(b[32:])),
                uint16(0x0d20),
                uint16(1),
                action,
                creators
            )
        );
    }

    // CE uses strictly ascending uint32 indices. EIP-712 hashes each as
    // one full word and excludes the count.
    function _indices(bytes calldata b, uint256 pos) private pure returns (bytes32 digest, uint256 count) {
        if (pos + 4 > b.length) revert InvalidTransaction();
        count = uint32(bytes4(b[pos:]));
        pos += 4;
        if (count == 0 || count > 64 || pos + 4 * count > b.length) revert InvalidTransaction();
        uint256[] memory values = new uint256[](count);
        for (uint256 i; i < count; ++i) {
            values[i] = uint32(bytes4(b[pos:]));
            if (i != 0 && values[i] <= values[i - 1]) revert InvalidTransaction();
            pos += 4;
        }
        digest = keccak256(abi.encodePacked(values));
    }

    // A direct proof is 65 bytes. A delegate proof appends the 20-byte wallet.
    function _proof(bytes calldata b, uint256 pos) private pure returns (bytes32 digest, uint256 end) {
        if (pos + 4 > b.length) revert InvalidTransaction();
        uint256 size = uint32(bytes4(b[pos:]));
        pos += 4;
        end = pos + size;
        if (end > b.length || (size != 65 && (size != 85 || bytes20(b[pos + 65:end]) == 0))) {
            revert InvalidTransaction();
        }
        digest = keccak256(b[pos:end]);
    }

    function _approve(bytes calldata b) private pure returns (bytes32) {
        if (b.length < 36 || bytes32(b) == 0) revert InvalidTransaction();
        uint256 count = uint32(bytes4(b[32:]));
        if (count == 0 || count > 8) revert InvalidTransaction();
        bytes32[] memory entries = new bytes32[](count);
        uint256 totalProofs = count;
        uint256 totalIndices;
        uint256 pos = 36;
        for (uint256 i; i < count; ++i) {
            if (pos + 33 > b.length || b[pos] != 0x01) revert InvalidTransaction();
            bytes32 account = bytes32(b[pos + 1:]);
            if (account == 0) revert InvalidTransaction();
            (bytes32 indices, uint256 n) = _indices(b, pos + 33);
            totalIndices += n;
            if (totalIndices > 64) revert InvalidTransaction();
            bytes32 proof;
            (proof, pos) = _proof(b, pos + 37 + 4 * n);
            if (pos + 4 > b.length) revert InvalidTransaction();
            uint256 co = uint32(bytes4(b[pos:]));
            pos += 4;
            totalProofs += co;
            if (totalProofs > 16) revert InvalidTransaction();
            bytes32[] memory extra = new bytes32[](co);
            for (uint256 j; j < co; ++j) {
                (extra[j], pos) = _proof(b, pos);
            }
            entries[i] = keccak256(
                abi.encode(
                    keccak256(bytes(ENTRY)), uint8(1), account, indices, proof, keccak256(abi.encodePacked(extra))
                )
            );
        }
        if (pos != b.length) revert InvalidTransaction();
        return keccak256(
            abi.encode(keccak256(abi.encodePacked(APPROVE, ENTRY)), bytes32(b), keccak256(abi.encodePacked(entries)))
        );
    }
}
