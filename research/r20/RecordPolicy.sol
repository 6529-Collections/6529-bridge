// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// An immutable NETWORK permission for one zero-value operation. The
/// application and the isolated native component test use this same policy.
/// Implementations must authenticate both the source and value before use.
abstract contract RecordPolicy {
    error WrongAction();
    error NotUsable();
    error AlreadyRecorded();

    bytes32 public constant NETWORK = keccak256(abi.encode(keccak256("6529.SystemAccount.v1"), keccak256("NETWORK")));
    bytes32 public constant ACTION_TYPE = keccak256("6529.SetRecord.v1");
    bytes32 public constant BODY = keccak256(
        "OutboundAuthorizeBody(uint64 destinationChainId,address receiver,bytes32 actionType,bytes32 payloadHash,uint64 validFromMs,uint64 validUntilMs)"
    );

    // Six BE16 rule parameters, then the BE64 seven-day NETWORK delay.
    // An incompatible policy needs an independently reviewed reader.
    bytes32 public constant POLICY = keccak256(
        abi.encode(
            keccak256("6529.ProtocolRule.v1"),
            keccak256("NETWORK"),
            keccak256(
                abi.encodePacked(uint16(2), uint16(3), uint16(1), uint16(2), uint16(1), uint16(2), uint64(604800000))
            )
        )
    );

    mapping(bytes32 eventId => bytes32 payload) public records;

    event Recorded(bytes32 indexed eventId, bytes32 indexed proposalId, bytes32 indexed blockRoot, bytes32 payload);

    function _eventId(bytes32 source, bytes32 proposalId) internal pure returns (bytes32) {
        return keccak256(abi.encodePacked("6529.Outbound.v1", source, NETWORK, proposalId));
    }

    function _checkRecord(bytes32 source, uint64 nativeMs, bytes32 proposalId, bytes32 payload, bytes calldata v)
        internal
        view
    {
        if (proposalId == 0 || payload == 0 || block.chainid != 31337) revert WrongAction();
        if (
            v.length != 280 || bytes4(v[:4]) != 0x16080001 || bytes32(v[4:36]) != source || bytes32(v[36:68]) != NETWORK
                || bytes32(v[68:100]) != proposalId || bytes32(v[100:132]) != POLICY
                || uint64(bytes8(v[164:172])) != block.chainid || address(bytes20(v[172:192])) != address(this)
                || bytes32(v[192:224]) != ACTION_TYPE
        ) revert WrongAction();
        bytes32 dataHash = keccak256(abi.encodePacked(payload));
        uint64 issued = uint64(bytes8(v[256:264]));
        uint64 start = uint64(bytes8(v[264:272]));
        uint64 end = uint64(bytes8(v[272:280]));
        if (
            bytes32(v[224:256]) != dataHash
                || bytes32(v[132:164])
                    != keccak256(
                        abi.encode(BODY, uint64(block.chainid), address(this), ACTION_TYPE, dataHash, start, end)
                    )
        ) revert WrongAction();
        uint256 nowMs = block.timestamp * 1000;
        if (issued == 0 || issued > nativeMs || nativeMs > nowMs || start > nowMs || nowMs >= end) revert NotUsable();
    }

    function _record(bytes32 id, bytes32 proposalId, bytes32 blockRoot, bytes32 payload) internal {
        if (records[id] != 0) revert AlreadyRecorded();
        records[id] = payload;
        emit Recorded(id, proposalId, blockRoot, payload);
    }
}
