// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "./ICheckpoints.sol";
import {Outbox} from "./Outbox.sol";

/// Historical observations for one Wave and one export destination. The
/// cumulative outbox proves publication even after an entry expires. A read
/// cannot consume the export, settle a job or authorize a treasury action.
contract WaveResult {
    bytes32 private constant POLICY =
        keccak256(abi.encode(keccak256("6529.ProtocolRule.v1"), keccak256("DECISION_EXPORT"), bytes32(0)));

    ICheckpoints public immutable checkpoints;
    bytes32 public immutable network;
    bytes32 public immutable wave;
    address public immutable exportLine;
    address public immutable openRegister;

    struct Winner {
        bytes32 entryId;
        uint8 rank;
        int128 score;
    }

    struct Observation {
        bytes32 blockRoot;
        uint64 height;
        bytes32 resultId;
        bytes32 outcomeHash;
        Winner[] winners;
    }

    error InvalidScope();
    error InvalidWinners();
    error InvalidProof();

    constructor(ICheckpoints source, bytes32 networkId, bytes32 waveId, address line, address register) {
        if (
            block.chainid != 31337 || address(source).code.length == 0 || networkId == 0 || waveId == 0
                || line == address(0) || register == address(0)
        ) revert InvalidScope();
        checkpoints = source;
        network = networkId;
        wave = waveId;
        exportLine = line;
        openRegister = register;
    }

    /// D is the scheduled result time in milliseconds. The caller names the
    /// decision and D. The proof binds both, the template hash and the whole
    /// ordered WinnerRef list. This view has no delivery window.
    function read(
        bytes32 decisionId,
        uint64 dMs,
        bytes32 outcomeHash,
        bytes calldata winnersCE,
        Outbox.Entry calldata e,
        Outbox.Proof calldata proof
    ) external view returns (Observation memory) {
        if (
            block.chainid != 31337 || decisionId == 0 || e.kind != 8 || e.issuerKind != 8 || e.issuer != wave
                || e.line != exportLine || e.register != openRegister || e.seq != 0 || e.policyHash != POLICY
        ) revert InvalidScope();

        Winner[] memory winners = decode(winnersCE);
        bytes32 dataHash = keccak256(
            abi.encode(keccak256("6529.OutboxDecision.v1"), decisionId, dMs, outcomeHash, keccak256(winnersCE))
        );
        (bytes32 sourceNetwork, bytes32 root, uint64 height,,) = checkpoints.checkpoint(proof.blockRoot);
        bytes32 id = Outbox.entryId(network, uint64(block.chainid), e);
        if (sourceNetwork != network || dataHash != e.dataHash || root == 0 || Outbox.root(id, e.index, proof) != root)
        {
            revert InvalidProof();
        }
        bytes32 resultId = keccak256(abi.encode(keccak256("6529.DerivedId.v1"), decisionId, dMs, uint16(0x060a)));
        return Observation(proof.blockRoot, height, resultId, outcomeHash, winners);
    }

    /// CE uses a big-endian uint32 length and exactly 49 bytes per WinnerRef.
    function decode(bytes calldata ce) private pure returns (Winner[] memory winners) {
        if (ce.length < 4) revert InvalidWinners();
        uint256 count = uint32(bytes4(ce[:4]));
        if (count > 16 || ce.length != 4 + count * 49) revert InvalidWinners();
        winners = new Winner[](count);
        for (uint256 i; i < count; ++i) {
            uint256 pos = 4 + i * 49;
            uint8 rank = uint8(ce[pos + 32]);
            if (rank != i + 1) revert InvalidWinners();
            winners[i] = Winner(bytes32(ce[pos:pos + 32]), rank, int128(uint128(bytes16(ce[pos + 33:pos + 49]))));
        }
    }
}
