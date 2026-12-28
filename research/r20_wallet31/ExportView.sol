// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox as List} from "../../src/Outbox.sol";
import {StateFields, StateV2} from "../../src/StateV2.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {Observation, PinnedReader} from "../r20/FinalizedArchive.sol";

interface IJump {
    function catchUp(bytes calldata data, bytes calldata path) external returns (FinalizedState memory);
    function latest() external view returns (FinalizedState memory);
}

/// A historical membership read for one daily TDH export. The export can lag the checkpoint.
contract ExportView is PinnedReader {
    error WrongState();
    error WrongWallet();
    error WrongExport();
    error Stale();

    bytes32 private constant DAILY_NETWORK = 0x25e6b17a932ef0ac9ee3d4931c7fa43f6a90758493f8939617d28dbfe043a070;
    bytes32 private constant CYCLE = keccak256("6529.TdhCycleRoot.v1");
    bytes32 private constant WALLET = keccak256("6529.TdhWalletLeaf.v1");
    bytes32 private constant ROOT = keccak256("6529.TdhWalletRoot.v1");

    struct Header {
        uint32 cycle;
        bytes32 tdhRuleId;
        uint64 cutoffNumber;
        bytes32 cutoffHash;
        uint64 cutoffTimestamp;
        uint32 walletCount;
        uint32 identityCount;
        uint64 totalTDH;
        bytes32 tokenRoot;
        uint32 tokenCount;
    }

    struct Standing {
        bytes32 cid;
        uint64 identityTDH;
        uint64 walletTDH;
        uint8 walletCount;
    }

    struct Opening {
        Standing standing;
        uint32 index;
        bytes32[] siblings;
    }

    struct Request {
        address wallet;
        uint32 cycle;
        bytes32 rule;
        uint64 maxAgeMs;
    }

    event ExportRead(bytes32 indexed root, address indexed wallet, uint32 indexed cycle, uint64 walletTDH);

    constructor(Origin memory o) PinnedReader(o) {
        if (o.verifierVersion != 31) revert WrongOrigin();
    }

    function _export(Header calldata h, bytes32 walletRoot) private pure returns (bytes32) {
        return keccak256(
            abi.encode(
                CYCLE,
                DAILY_NETWORK,
                h.cycle,
                uint64(h.cycle) * 86400,
                h.tdhRuleId,
                h.cutoffNumber,
                h.cutoffHash,
                h.cutoffTimestamp,
                walletRoot,
                h.walletCount,
                h.identityCount,
                h.totalTDH,
                h.tokenRoot,
                h.tokenCount
            )
        );
    }

    /// The caller selects the wallet, export cycle and TDH rule. No principal or current balance is inferred.
    function walletAtExport(
        Observation calldata o,
        StateFields calldata s,
        address wallet,
        Header calldata h,
        Opening calldata p
    ) public view returns (Standing memory) {
        _checkObservation(o);
        FinalizedState calldata e = o.selected;
        if (
            StateV2.hash(s) != e.stateRoot || s.networkId != network || s.ruleVersion != e.rule
                || s.ruleScheduleRoot != schedule || s.rosterRoot != e.rosterRoot || s.height != e.height
                || s.nativeTime != e.nativeTimeMs || s.epoch != e.epoch
        ) revert WrongState();
        if (wallet == address(0) || p.standing.walletCount == 0 || p.index >= h.walletCount || p.siblings.length > 32) {
            revert WrongWallet();
        }
        bytes32 leaf = keccak256(abi.encode(WALLET, wallet, p.standing));
        bytes32 wallets = List.openClass(ROOT, leaf, p.index, h.walletCount, p.siblings);
        if (h.cycle == 0 || s.tdhExportHash == 0 || _export(h, wallets) != s.tdhExportHash) revert WrongExport();
        return p.standing;
    }

    /// A caller can require both the current accepted root's age and an explicit export cycle.
    function readLatest(
        Request calldata q,
        Observation calldata o,
        StateFields calldata s,
        Header calldata h,
        Opening calldata p
    ) public view returns (Standing memory) {
        Standing memory value = walletAtExport(o, s, q.wallet, h, p);
        uint256 nowMs = block.timestamp * 1000;
        if (
            IJump(address(archive)).latest().blockRoot != o.selected.blockRoot || h.cycle != q.cycle
                || h.tdhRuleId != q.rule || q.maxAgeMs == 0 || nowMs < s.nativeTime || nowMs - s.nativeTime > q.maxAgeMs
        ) revert Stale();
        return value;
    }

    /// Failure to open the requested wallet rolls back just this transaction, including its publication.
    function catchUpAndRead(
        bytes calldata evidence,
        bytes calldata path,
        Request calldata q,
        Observation calldata o,
        StateFields calldata s,
        Header calldata h,
        Opening calldata p
    ) external returns (Standing memory value) {
        FinalizedState memory selected = IJump(address(archive)).catchUp(evidence, path);
        if (selected.blockRoot != o.selected.blockRoot) revert WrongCheckpoint();
        value = readLatest(q, o, s, h, p);
        emit ExportRead(selected.blockRoot, q.wallet, h.cycle, value.walletTDH);
    }
}
