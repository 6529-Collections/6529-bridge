// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

interface ITripleVerifier {
    struct Duty {
        bytes key;
        bytes message;
        uint64 duty;
        uint64 first;
        bytes32 signatureHash;
    }

    function PROGRAM() external view returns (bytes32);
    function paramsHash() external view returns (bytes32);
    function headerHash() external view returns (bytes32);
    function verify(Duty[3] calldata duties, bytes calldata evidence) external returns (bool);
}

/// One checked execution binds three exact duties. Nobody reserves a batch or earns a fee.
/// A new proof can overlap an existing statement. Reject only a complete replay.
contract TripleTable {
    error WrongVerifier();
    error WrongTuple();
    error AlreadyProved();
    error MissingProof();
    error InvalidProof();

    uint64 private constant FIRST = 288;
    bytes32 public constant PROGRAM = 0xc80a9b014c7faf725c670996881a253c218ac12692bc33e7477bda1ba8d1c248;
    ITripleVerifier public immutable verifier;
    bytes32 public immutable runtime;
    bytes32 public immutable domain;
    mapping(bytes32 => bool) public proved;

    event Recorded(bytes32 indexed statement, bytes32 indexed signatureHash, address indexed submitter);

    constructor(ITripleVerifier v, bytes32 expectedRuntime, bytes32 params, bytes32 header) {
        if (
            block.chainid != 31337 || address(v).code.length == 0 || address(v).codehash != expectedRuntime
                || v.PROGRAM() != PROGRAM || v.paramsHash() != params || v.headerHash() != header || params == 0
                || header == 0
        ) revert WrongVerifier();
        verifier = v;
        runtime = expectedRuntime;
        domain = keccak256(
            abi.encode(keccak256("6529.TrialStoneTriple.v1"), PROGRAM, expectedRuntime, params, header, FIRST)
        );
    }

    function statement(bytes calldata key, bytes calldata message, uint32 leaf, bytes32 signatureHash)
        public
        view
        returns (bytes32)
    {
        if (key.length != 40 || message.length != 40 || leaf < 24 || leaf > 32 || signatureHash == 0) {
            revert WrongTuple();
        }
        return keccak256(abi.encode(domain, key, message, leaf, signatureHash));
    }

    function record(ITripleVerifier.Duty[3] calldata duties, bytes calldata evidence) external {
        if (block.chainid != 31337 || address(verifier).codehash != runtime) revert WrongVerifier();
        bytes32[3] memory ids;
        bool fresh;
        for (uint256 i; i < 3; ++i) {
            ITripleVerifier.Duty calldata d = duties[i];
            if (d.first != FIRST || d.duty < 312 || d.duty > 320) revert WrongTuple();
            // forge-lint: disable-next-line(unsafe-typecast)
            ids[i] = statement(d.key, d.message, uint32(d.duty - FIRST), d.signatureHash);
            if (!proved[ids[i]]) fresh = true;
        }
        if (!fresh) revert AlreadyProved();
        if (!verifier.verify(duties, evidence)) revert InvalidProof();
        for (uint256 i; i < 3; ++i) {
            if (proved[ids[i]]) continue;
            proved[ids[i]] = true;
            emit Recorded(ids[i], duties[i].signatureHash, msg.sender);
        }
    }

    function verify(bytes calldata key, bytes calldata message, uint32 expectedLeaf, bytes calldata digest)
        external
        view
        returns (bool)
    {
        if (block.chainid != 31337 || address(verifier).codehash != runtime) revert WrongVerifier();
        if (digest.length != 32) revert WrongTuple();
        if (!proved[statement(key, message, expectedLeaf, bytes32(digest))]) revert MissingProof();
        return true;
    }
}
