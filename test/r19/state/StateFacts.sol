// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState, IStateBridge} from "./IStateBridge.sol";
import {Outbox as List} from "../../../src/Outbox.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {WalletTdhReader} from "../../../src/r19/WalletTdhReader.sol";

/// Read facts at the latest authenticated block. Callers choose the verifier,
/// anchor, exact block and keys independently of the proof service. No update,
/// payment, age limit, credential check or asset action occurs during a read.
contract StateFacts {
    error WrongBridge();
    error WrongSnapshot();
    error WrongQuery();
    error UnsupportedRule();
    error InvalidRecord();
    error InactiveIdentity();
    error NoWalletOpening();
    error NoNativeOutcome();

    IStateBridge public immutable bridge;
    bytes32 public immutable bootstrap;
    bytes32 private constant BLOCK = keccak256("6529.BlockRoot.v1");
    // The native daily commitment uses DAILY_NETWORK_ID even on a devnet.
    bytes32 private constant DAILY_NETWORK = 0x25e6b17a932ef0ac9ee3d4931c7fa43f6a90758493f8939617d28dbfe043a070;

    struct Winner {
        bytes32 entryId;
        uint8 rank;
        int128 score;
    }

    constructor(IStateBridge bridge_, bytes32 pin) {
        if (address(bridge_).code.length == 0 || pin == 0 || bridge_.bootstrap() != pin) revert WrongBridge();
        bridge = bridge_;
        bootstrap = pin;
    }

    function _snapshot(bytes32 root) private view returns (FinalizedState memory s) {
        if (bridge.bootstrap() != bootstrap) revert WrongBridge();
        s = bridge.latest();
        if (
            s.blockRoot != root || root == 0 || s.network == 0 || s.stateRoot == 0 || s.height == 0 || s.rule == 0
                || s.nativeTimeMs == 0 || s.epoch == 0 || s.height > s.slot
        ) revert WrongSnapshot();
    }

    /// A StateProof authenticates its State.v2 preimage and fields hash against
    /// blockRoot. Require that the same fields hash also opens the bridge's
    /// stateRoot. Cross-check exposed fields including a potentially lagged time.
    function _open(FinalizedState memory s, bytes memory key, bytes calldata proof)
        private
        pure
        returns (bytes calldata record)
    {
        record = StateProof.verify(s.blockRoot, key, proof);
        bytes calldata f = proof[38:458];
        if (
            keccak256(abi.encode(BLOCK, uint16(1), s.stateRoot, bytes32(proof[6:38]))) != s.blockRoot
                || bytes32(f[:32]) != s.network || uint32(bytes4(f[32:36])) != s.rule
                || uint64(bytes8(f[36:44])) != s.height || uint64(bytes8(f[44:52])) != s.nativeTimeMs
                || uint64(bytes8(f[52:60])) > s.epoch || bytes32(f[252:284]) != s.rosterRoot
                || bytes32(f[388:420]) != s.scheduleRoot
        ) {
            revert WrongSnapshot();
        }
    }

    /// A stored record includes family and schema. Only proven absence returns (false, "").
    function value(bytes32 blockRoot, bytes calldata key, bytes calldata proof)
        external
        view
        returns (bool present, bytes memory record)
    {
        record = _open(_snapshot(blockRoot), key, proof);
        present = record.length != 0;
    }

    /// Read the bridge once. An empty element denotes proven absence for its key.
    /// Every proof must authenticate the same block, including across state trees.
    function values(bytes32 blockRoot, bytes[] calldata keys, bytes[] calldata proofs)
        external
        view
        returns (bytes[] memory records)
    {
        if (keys.length == 0 || keys.length != proofs.length) revert WrongQuery();
        FinalizedState memory s = _snapshot(blockRoot);
        records = new bytes[](keys.length);
        records[0] = _open(s, keys[0], proofs[0]);
        for (uint256 i = 1; i < keys.length; ++i) {
            records[i] = StateProof.verify(blockRoot, keys[i], proofs[i]);
        }
    }

    /// Typed readers interpret only the profiled rule and record layouts.
    function _typed(bytes32 root, uint32 firstRule) private view returns (FinalizedState memory s) {
        s = _snapshot(root);
        if (s.rule < firstRule || s.rule > 19) revert UnsupportedRule();
    }

    /// Eligibility helper for active people. Read other principal statuses
    /// through value() if the application has a different policy.
    function identity(bytes32 blockRoot, address wallet, bytes[2] calldata proofs)
        external
        view
        returns (bytes32 principal, bool bound)
    {
        if (wallet == address(0)) revert WrongQuery();
        FinalizedState memory s = _typed(blockRoot, 6);
        bytes calldata b = _open(s, abi.encodePacked(hex"0102", wallet), proofs[0]);
        if (b.length == 0) {
            if (proofs[1].length != 0) revert WrongQuery();
            return (0, false);
        }
        if (b.length != 74 || bytes4(b[:4]) != 0x01020001) revert InvalidRecord();
        principal = bytes32(b[4:36]);
        if (principal == 0) revert InvalidRecord();
        bytes calldata p = StateProof.verify(blockRoot, abi.encodePacked(hex"0101", principal), proofs[1]);
        if (p.length < 60 || bytes2(p[4:6]) != 0x0101) revert InactiveIdentity();
        uint256 n = uint32(bytes4(p[34:38]));
        if (n > 15 || p.length < 60 + n || uint8(b[73]) >= uint8(p[50 + n]) || p[55 + n] != 0) revert InvalidRecord();
        uint256 merged = uint32(bytes4(p[56 + n:60 + n]));
        if (merged > 8) revert InvalidRecord();
        uint256 end = 60 + n + merged * 32;
        uint16 version = uint16(bytes2(p[2:4]));
        if (version == 2 && s.rule >= 17) {
            if (p.length != end + 1 || p[end] == 0 || uint8(p[end]) > 3) revert InvalidRecord();
        } else if (version != 1 || p.length != end) {
            revert InvalidRecord();
        }
        bound = true;
    }

    /// Principal RatingTotal. REP uses matter 1 and either a category ID
    /// or 32 bytes of 0xff for ALL. NIC uses matter 2 with zero category.
    /// In ALL, separate categories from the same rater may count separately.
    function rating(bytes32 blockRoot, bytes32 principal, uint8 matter, bytes32 category, bytes calldata proof)
        external
        view
        returns (int128 score, uint64 raters, bool present)
    {
        if (principal == 0 || !(matter == 1 && category != 0 || matter == 2 && category == 0)) {
            revert WrongQuery();
        }
        bytes calldata v =
            _open(_typed(blockRoot, 6), abi.encodePacked(hex"070401", principal, matter, category), proof);
        if (v.length == 0) return (0, 0, false);
        if (v.length != 28 || bytes4(v[:4]) != 0x07040001) revert InvalidRecord();
        return (int128(uint128(bytes16(v[4:20]))), uint64(bytes8(v[20:28])), true);
    }

    /// Daily wallet TDH and the TDH of its consolidation at the applied cycle.
    /// identityTDH describes that day's group. A later binding can differ.
    function walletTdh(bytes32 blockRoot, address wallet, WalletTdhReader.Proofs calldata proofs)
        external
        view
        returns (uint32 cycle, bytes32 ruleId, WalletTdhReader.Standing memory standing)
    {
        if (wallet == address(0)) revert WrongQuery();
        bytes calldata meta = _open(_typed(blockRoot, 1), hex"0001", proofs.meta);
        if (meta.length != 8 || bytes4(meta[:4]) != 0x00010001) revert InvalidRecord();
        cycle = uint32(bytes4(meta[4:]));
        if (cycle == 0) revert NoWalletOpening();
        bytes calldata d = StateProof.verify(blockRoot, abi.encodePacked(hex"0d03", cycle), proofs.day);
        if (
            d.length != 284 || bytes4(d[:4]) != 0x0d030001 || uint64(bytes8(d[4:12])) != uint64(cycle) * 1 days
                || _cycleRoot(cycle, d) != bytes32(proofs.meta[194:226])
        ) revert InvalidRecord();
        ruleId = bytes32(d[12:44]);
        standing = proofs.standing;
        uint32 count = uint32(bytes4(d[124:128]));
        bytes32 leaf = keccak256(abi.encode(keccak256("6529.TdhWalletLeaf.v1"), wallet, standing));
        if (
            standing.walletCount == 0 || proofs.index >= count
                || List.openClass(keccak256("6529.TdhWalletRoot.v1"), leaf, proofs.index, count, proofs.siblings)
                    != bytes32(d[92:124])
        ) revert NoWalletOpening();
    }

    function _cycleRoot(uint32 cycle, bytes calldata d) private pure returns (bytes32) {
        return keccak256(
            abi.encode(
                keccak256("6529.TdhCycleRoot.v1"),
                DAILY_NETWORK,
                cycle,
                uint64(bytes8(d[4:12])),
                bytes32(d[12:44]),
                uint64(bytes8(d[44:52])),
                bytes32(d[52:84]),
                uint64(bytes8(d[84:92])),
                bytes32(d[92:124]),
                uint32(bytes4(d[124:128])),
                uint32(bytes4(d[128:132])),
                uint64(bytes8(d[132:140])),
                bytes32(d[140:172]),
                uint32(bytes4(d[172:176]))
            )
        );
    }

    /// Current Main Stage designation in Rule 19. A reset removes this record.
    /// This alone does not establish the execution of a particular proposal.
    function mainStage(bytes32 blockRoot, bytes calldata proof)
        external
        view
        returns (bytes32 decisionId, bool present)
    {
        bytes calldata v = _open(_typed(blockRoot, 19), hex"0f06", proof);
        if (v.length == 0) return (0, false);
        if (v.length != 36 || bytes4(v[:4]) != 0x0f060001 || bytes32(v[4:]) == 0) revert InvalidRecord();
        return (bytes32(v[4:]), true);
    }

    /// Native DECIDED result at FINAL stage. A still-running count, imported
    /// result, skipped round or cancellation cannot stand in for a native vote.
    function outcome(bytes32 blockRoot, bytes32 id, uint64 atMs, bytes calldata proof)
        external
        view
        returns (bytes32 outcomeHash, uint64 settledHeight, Winner[] memory winners, bool present)
    {
        if (id == 0) revert WrongQuery();
        FinalizedState memory s = _typed(blockRoot, 7);
        bytes calldata v = _open(s, abi.encodePacked(hex"060a", id, atMs), proof);
        if (v.length == 0) return (0, 0, new Winner[](0), false);
        if (v.length < 63 || bytes4(v[:4]) != 0x060a0001) revert InvalidRecord();
        uint256 count = uint32(bytes4(v[13:17]));
        uint256 end = 17 + 69 * count;
        if (count > 16 || v.length != end + 46) revert InvalidRecord();
        settledHeight = uint64(bytes8(v[end + 32:end + 40]));
        if (
            v[8] != 0x02 || v[end + 40] != 0x03 || v[end + 45] != 0x01 || settledHeight == 0 || settledHeight > s.height
        ) revert NoNativeOutcome();
        outcomeHash = bytes32(v[end:end + 32]);
        winners = new Winner[](count);
        for (uint256 i; i < count; ++i) {
            uint256 pos = 17 + i * 69;
            uint8 rank = uint8(v[pos + 32]);
            if (rank != i + 1) revert InvalidRecord();
            winners[i] = Winner(bytes32(v[pos:pos + 32]), rank, int128(uint128(bytes16(v[pos + 33:pos + 49]))));
        }
        present = true;
    }

    /// Read only principal (1) or address (2) Balance entries. Escrows and
    /// other protocol accounts use other kinds. No transfer authority follows.
    function balance(bytes32 blockRoot, uint8 holderKind, bytes32 holder, bytes32 assetId, bytes calldata proof)
        external
        view
        returns (uint128 amount, bool present)
    {
        if (holder == 0 || assetId == 0 || !(holderKind == 1 || holderKind == 2 && uint256(holder) >> 160 == 0)) {
            revert WrongQuery();
        }
        bytes calldata v = _open(_typed(blockRoot, 1), abi.encodePacked(hex"0901", holderKind, holder, assetId), proof);
        if (v.length == 0) return (0, false);
        if (v.length != 20 || bytes4(v[:4]) != 0x09010001) revert InvalidRecord();
        return (uint128(bytes16(v[4:])), true);
    }

    /// Numbered native NFT Unit. Require HELD (1) before using the holder.
    /// PENDING (2) and BURNED (3) also have records. Locks can restrict a held unit.
    function unit(bytes32 blockRoot, bytes32 work, uint8 classIndex, uint64 serial, bytes calldata proof)
        external
        view
        returns (address holder, uint8 status, uint16 flags, bool present)
    {
        if (work == 0) revert WrongQuery();
        bytes calldata v = _open(_typed(blockRoot, 12), abi.encodePacked(hex"1711", work, classIndex, serial), proof);
        if (v.length == 0) return (address(0), 0, 0, false);
        if (v.length != 337 || bytes4(v[:4]) != 0x17110001 || bytes12(v[4:16]) != 0) revert InvalidRecord();
        holder = address(bytes20(v[16:36]));
        status = uint8(v[36]);
        if (status < 1 || status > 3 || (status == 1) != (holder != address(0))) revert InvalidRecord();
        return (holder, status, uint16(bytes2(v[37:39])), true);
    }
}
