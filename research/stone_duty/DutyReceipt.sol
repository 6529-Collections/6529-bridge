// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// The pinned Stone verifier checks the Cairo executable and reconstructs its seven outputs.
/// The last two words bind the signature to the exact bytes in the native sidecar.
interface IStoneDuty {
    function PROGRAM() external view returns (bytes32);
    function paramsHash() external view returns (bytes32);
    function headerHash() external view returns (bytes32);
    function proofWords() external view returns (uint256);

    function verify(
        bytes calldata key,
        bytes calldata message,
        uint64 duty,
        uint64 first,
        bytes32 signatureHash,
        bytes calldata evidence
    ) external returns (bool);
}

/// @notice Test whether an Ethereum verifier can replace exactly one direct signature check.
/// @dev The caller independently pins the deployment, including the CPU, program, parameters,
/// registry and header. This cache grants no authority over a state root, roster or fee.
contract DutyReceipt {
    error WrongVerifier();
    error WrongTuple();
    error AlreadyProved();
    error MissingProof();
    error InvalidProof();

    uint64 private constant DUTY = 313;
    uint64 private constant FIRST = 288;
    bytes32 public constant PROGRAM = 0xeab77f5c9e3bd7b0f6cc5110283238e3d925ccb4f3a017a088abe8057724978a;
    IStoneDuty public immutable verifier;
    bytes32 public immutable runtime;
    bytes32 public immutable domain;
    mapping(bytes32 => bool) public proved;

    event Recorded(bytes32 indexed statement, bytes32 indexed signatureHash, address indexed submitter);

    constructor(IStoneDuty v, bytes32 expectedRuntime, bytes32 params, bytes32 header, uint256 size) {
        if (
            block.chainid != 31337 || address(v).code.length == 0 || address(v).codehash != expectedRuntime
                || v.PROGRAM() != PROGRAM || v.paramsHash() != params || v.headerHash() != header
                || v.proofWords() != size || size == 0 || params == 0 || header == 0
        ) revert WrongVerifier();
        verifier = v;
        runtime = expectedRuntime;
        domain = keccak256(
            abi.encode(keccak256("6529.TrialStoneDuty.v1"), PROGRAM, expectedRuntime, params, header, size, DUTY, FIRST)
        );
    }

    function statement(bytes calldata key, bytes calldata message, bytes32 signatureHash)
        public
        view
        returns (bytes32)
    {
        if (key.length != 40 || message.length != 40 || signatureHash == 0) revert WrongTuple();
        return keccak256(abi.encode(domain, key, message, signatureHash));
    }

    /// Anyone can stage a proof. A false result or revert leaves no record.
    function record(bytes calldata key, bytes calldata message, bytes32 signatureHash, bytes calldata evidence)
        external
    {
        if (block.chainid != 31337 || address(verifier).codehash != runtime) revert WrongVerifier();
        bytes32 id = statement(key, message, signatureHash);
        if (proved[id]) revert AlreadyProved();
        if (!verifier.verify(key, message, DUTY, FIRST, signatureHash, evidence)) revert InvalidProof();
        proved[id] = true;
        emit Recorded(id, signatureHash, msg.sender);
    }

    /// Match the existing NativeShs ABI. NativeDuty supplies the key, exact message and
    /// physical leaf from the old finalized enrollment. The relayer supplies only a digest.
    function verify(bytes calldata key, bytes calldata message, uint32 expectedLeaf, bytes calldata digest)
        external
        view
        returns (bool)
    {
        if (block.chainid != 31337 || address(verifier).codehash != runtime) revert WrongVerifier();
        if (expectedLeaf != DUTY - FIRST || digest.length != 32) revert WrongTuple();
        if (!proved[statement(key, message, bytes32(digest))]) revert MissingProof();
        return true;
    }
}
