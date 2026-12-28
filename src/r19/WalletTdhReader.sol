// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox as List} from "../Outbox.sol";
import {ICheckpoints} from "./ICheckpoints.sol";
import {StateProof} from "./StateProof.sol";

/// Membership in the applied day's wallet list. The consolidation describes that day.
/// This opening makes no assertion about principal bindings, principal TDH or Level.
contract WalletTdhReader {
    error WrongSnapshot();
    error WrongCycle();
    error WrongExport();
    error WrongWallet();
    error StaleSnapshot();

    // chain-tx::ids::DAILY_NETWORK_ID is fixed even when the block network differs.
    bytes32 private constant DAILY_NETWORK = 0x25e6b17a932ef0ac9ee3d4931c7fa43f6a90758493f8939617d28dbfe043a070;
    bytes32 private constant CYCLE = keccak256("6529.TdhCycleRoot.v1");
    bytes32 private constant WALLET = keccak256("6529.TdhWalletLeaf.v1");
    bytes32 private constant ROOT = keccak256("6529.TdhWalletRoot.v1");

    ICheckpoints public immutable checkpoints;
    bytes32 public immutable network;

    struct Query {
        bytes32 blockRoot;
        uint64 height;
        uint32 cycle;
        bytes32 tdhRuleId;
        address wallet;
    }

    // These four fields follow the wallet address in the native leaf's ABI.
    struct Standing {
        bytes32 cid;
        uint64 identityTDH;
        uint64 walletTDH;
        uint8 walletCount;
    }

    struct Proofs {
        bytes meta;
        bytes day;
        Standing standing;
        uint32 index;
        bytes32[] siblings;
    }

    struct Result {
        Query query;
        uint64 sourceTime;
        uint64 boundary;
        bytes32 tdhExportHash;
        Standing standing;
    }

    constructor(ICheckpoints checkpoints_, bytes32 network_) {
        checkpoints = checkpoints_;
        network = network_;
    }

    /// The cycle must be the one applied at the requested block. A missing opening reverts.
    function historical(Query calldata q, Proofs calldata proofs) public view returns (Result memory result) {
        (bytes32 id,, uint64 height, uint64 sourceTime,) = checkpoints.checkpoint(q.blockRoot);
        if (id != network || height != q.height) revert WrongSnapshot();
        bytes calldata meta = StateProof.verify(q.blockRoot, hex"0001", proofs.meta);
        if (meta.length != 8 || bytes4(meta[:4]) != 0x00010001 || q.cycle == 0 || uint32(bytes4(meta[4:])) != q.cycle) {
            revert WrongCycle();
        }
        // StateProof v1 places the 420-byte StateCommitment after its 38-byte header.
        bytes calldata fields = proofs.meta[38:458];
        if (
            bytes32(fields[:32]) != network || uint32(bytes4(fields[32:36])) != 19
                || uint64(bytes8(fields[36:44])) != height || uint64(bytes8(fields[44:52])) / 1000 != sourceTime
        ) revert WrongSnapshot();
        bytes32 exportHash = bytes32(fields[156:188]);
        bytes calldata day = StateProof.verify(q.blockRoot, abi.encodePacked(hex"0d03", q.cycle), proofs.day);
        if (
            day.length != 284 || bytes4(day[:4]) != 0x0d030001 || bytes32(day[12:44]) != q.tdhRuleId || exportHash == 0
                || _cycleRoot(q.cycle, day) != exportHash
        ) revert WrongExport();

        bytes32 leaf = keccak256(abi.encode(WALLET, q.wallet, proofs.standing));
        uint32 count = uint32(bytes4(day[124:128]));
        if (
            proofs.standing.walletCount == 0
                || List.openClass(ROOT, leaf, proofs.index, count, proofs.siblings) != bytes32(day[92:124])
        ) revert WrongWallet();
        return Result(q, sourceTime, uint64(bytes8(day[4:12])), exportHash, proofs.standing);
    }

    /// Check age in seconds from the source block, independently of the requested cycle.
    function current(Query calldata q, Proofs calldata proofs, uint64 maxAge)
        external
        view
        returns (Result memory result)
    {
        if (checkpoints.latest(network) != q.blockRoot) revert WrongSnapshot();
        result = historical(q, proofs);
        if (maxAge == 0 || result.sourceTime > block.timestamp || block.timestamp - result.sourceTime > maxAge) {
            revert StaleSnapshot();
        }
    }

    // TdhDay stores cycle in its key. Changes, pairs and actors occupy the final 108 bytes
    // of the value and are covered by the state proof alone (chain-exec::daily).
    function _cycleRoot(uint32 cycle, bytes calldata day) private pure returns (bytes32) {
        return keccak256(
            abi.encode(
                CYCLE,
                DAILY_NETWORK,
                cycle,
                uint64(bytes8(day[4:12])), // boundary
                bytes32(day[12:44]), // TDH rule
                uint64(bytes8(day[44:52])), // cutoff block
                bytes32(day[52:84]), // cutoff hash
                uint64(bytes8(day[84:92])), // cutoff time
                bytes32(day[92:124]), // wallet root
                uint32(bytes4(day[124:128])), // wallets
                uint32(bytes4(day[128:132])), // identities
                uint64(bytes8(day[132:140])), // total TDH
                bytes32(day[140:172]), // token root
                uint32(bytes4(day[172:176])) // tokens
            )
        );
    }
}
