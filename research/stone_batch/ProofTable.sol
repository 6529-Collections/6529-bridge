// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

interface IIndexedDutyProof {
    function PROGRAM() external view returns (bytes32);
    function paramsHash() external view returns (bytes32);
    function headerHash() external view returns (bytes32);
    function verify(
        bytes calldata key,
        bytes calldata message,
        uint64 duty,
        uint64 first,
        bytes32 signatureHash,
        bytes calldata evidence
    ) external returns (bool);
}

/// One transparent execution proof per selected native duty, all under the same program.
/// Recording a fact cannot change a checkpoint. The link must reconstruct the exact tuple
/// using the previously authorized validator's role key, native message and physical leaf.
contract ProofTable {
    error WrongVerifier();
    error WrongTuple();
    error AlreadyProved();
    error MissingProof();
    error InvalidProof();

    uint64 private constant FIRST = 288;
    bytes32 public constant PROGRAM = 0xeab77f5c9e3bd7b0f6cc5110283238e3d925ccb4f3a017a088abe8057724978a;
    IIndexedDutyProof public immutable verifier;
    bytes32 public immutable runtime;
    bytes32 public immutable domain;
    mapping(bytes32 => bool) public proved;

    event Recorded(bytes32 indexed statement, bytes32 indexed signatureHash, address indexed submitter);

    constructor(IIndexedDutyProof v, bytes32 expectedRuntime, bytes32 params, bytes32 header) {
        if (
            block.chainid != 31337 || address(v).code.length == 0 || address(v).codehash != expectedRuntime
                || v.PROGRAM() != PROGRAM || v.paramsHash() != params || v.headerHash() != header || params == 0
                || header == 0
        ) revert WrongVerifier();
        verifier = v;
        runtime = expectedRuntime;
        domain = keccak256(
            abi.encode(keccak256("6529.TrialStoneTable.v1"), PROGRAM, expectedRuntime, params, header, FIRST)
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

    function record(
        bytes calldata key,
        bytes calldata message,
        uint32 leaf,
        bytes32 signatureHash,
        bytes calldata evidence
    ) external {
        if (block.chainid != 31337 || address(verifier).codehash != runtime) {
            revert WrongVerifier();
        }
        bytes32 id = statement(key, message, leaf, signatureHash);
        if (proved[id]) revert AlreadyProved();
        if (!verifier.verify(key, message, FIRST + leaf, FIRST, signatureHash, evidence)) revert InvalidProof();
        proved[id] = true;
        emit Recorded(id, signatureHash, msg.sender);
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
