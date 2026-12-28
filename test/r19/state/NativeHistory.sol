// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {Outbox as List} from "../../../src/Outbox.sol";
import {FinalizedState, IStateBridge} from "./IStateBridge.sol";

/// @notice Open the validator's TxHistory.v2 accumulator against an authenticated end state.
/// @dev The caller authenticates E by native consensus. These proofs do not establish finality.
/// Ancestry binds the historical block root and height only. A separate opening of that
/// block's header is needed to authenticate any other historical fields.
library NativeHistory {
    struct Proof {
        bytes context;
        bytes32 txSectionRoot;
        uint32 txCount;
        bytes32[] siblings;
    }

    struct Transaction {
        uint64 height;
        uint32 index;
        bytes32 id;
        bytes32 signaturesHash;
        bytes32[] siblings;
    }

    error WrongState();
    error WrongAncestor();
    error BadWitness();
    error BadPath();
    error WrongHistory();
    error WrongTransaction();

    bytes32 private constant SECTION = keccak256("6529.BodySection.v1");

    /// Decode a strict successor proof. Version 1 carries an exact 128-byte
    /// BlockContext, a TXS commitment, and bottom-up siblings with no padding.
    function decode(bytes calldata witness) internal pure returns (Proof memory proof) {
        if (witness.length < 167 || bytes2(witness) != 0x0101) revert BadWitness();
        uint256 n = uint8(witness[166]);
        if (n > 64 || witness.length != 167 + 32 * n) revert BadWitness();
        proof.context = witness[2:130];
        proof.txSectionRoot = bytes32(witness[130:162]);
        proof.txCount = uint32(bytes4(witness[162:166]));
        proof.siblings = new bytes32[](n);
        for (uint256 i; i < n; ++i) {
            proof.siblings[i] = bytes32(witness[167 + 32 * i:]);
        }
    }

    /// Returns false for the exact identity encoding. Never count identity as an advance.
    function verify(FinalizedState memory a, FinalizedState memory e, StateFields memory state, bytes calldata witness)
        internal
        pure
        returns (bool advanced)
    {
        if (witness.length == 2 && bytes2(witness) == 0x0100) {
            _state(e, state);
            if (a.height != e.height || a.network != e.network || a.blockRoot != e.blockRoot) revert WrongAncestor();
            return false;
        }
        ancestry(a, e, state, decode(witness));
        return true;
    }

    /// Open the successor of A. Blocks with no transactions also append one leaf.
    function ancestry(FinalizedState memory a, FinalizedState memory e, StateFields memory state, Proof memory proof)
        internal
        pure
    {
        if (a.network != e.network || a.height >= e.height) revert WrongAncestor();
        (, bytes32 parent) = _block(e, state, proof, a.height + 1);
        if (parent != a.blockRoot) revert WrongAncestor();
    }

    /// Proves inclusion at a specific height and zero-based index. signaturesHash
    /// is keccak256(CE(list<Signature>)). No transaction result is implied.
    function inclusion(FinalizedState memory e, StateFields memory state, Proof memory proof, Transaction memory tx_)
        internal
        pure
        returns (uint64 nativeTimeMs)
    {
        (nativeTimeMs,) = _block(e, state, proof, tx_.height);
        bytes32 item = keccak256(abi.encode(keccak256("6529.TxLeaf.v1"), tx_.id, tx_.signaturesHash));
        if (openList(SECTION, item, tx_.index, proof.txCount, tx_.siblings) != proof.txSectionRoot) {
            revert WrongTransaction();
        }
    }

    function _state(FinalizedState memory e, StateFields memory state) private pure {
        // A skipped epoch boundary can finalize a block from an earlier
        // epoch. The state root pins its own epoch. The bridge checks the schedule.
        if (
            e.blockRoot == 0 || state.networkId != e.network || state.height != e.height || state.epoch > e.epoch
                || state.nativeTime != e.nativeTimeMs || state.ruleVersion != e.rule || state.rosterRoot != e.rosterRoot
                || state.ruleScheduleRoot != e.scheduleRoot || StateV2.hash(state) != e.stateRoot
        ) revert WrongState();
    }

    function _block(FinalizedState memory e, StateFields memory state, Proof memory proof, uint64 height)
        private
        pure
        returns (uint64 nativeTimeMs, bytes32 parent)
    {
        _state(e, state);
        if (height == 0 || height > e.height || proof.context.length != 128) revert BadWitness();
        if (proof.txCount == 0 && proof.txSectionRoot != keccak256(abi.encode(SECTION, 0, bytes32(0)))) {
            revert BadWitness();
        }
        // CE(BlockContext) starts with slot:u64, timeMs:u64, epoch:u64, day:u32,
        // rule:u32 and parent:bytes32. Hash all 128 bytes including proposer and mix.
        uint256 first;
        (first, parent) = abi.decode(proof.context, (uint256, bytes32));
        nativeTimeMs = uint64(first >> 128);
        bytes32 leaf = keccak256(
            abi.encode(
                keccak256("6529.TxHistoryLeaf.v2"),
                height,
                nativeTimeMs,
                keccak256(proof.context),
                proof.txSectionRoot,
                proof.txCount
            )
        );
        if (openList(keccak256("6529.TxHistory.v2"), leaf, height - 1, e.height, proof.siblings) != state.txHistoryAcc)
        {
            revert WrongHistory();
        }
    }

    // P28, extending the shared Outbox node operation to uint64 history lengths.
    // The last odd node advances without a sibling. Width arithmetic is widened
    // so a length of 2**64 - 1 is representable at every step.
    function openList(bytes32 tag, bytes32 item, uint64 index, uint64 count, bytes32[] memory path)
        internal
        pure
        returns (bytes32)
    {
        if (index >= count) revert BadPath();
        uint256 used;
        for (uint256 width = count; width > 1; width = (width + 1) >> 1) {
            if ((index ^ 1) < width) {
                if (used >= path.length) revert BadPath();
                bytes32 other = path[used++];
                item = (index & 1) == 0 ? List.node(item, other) : List.node(other, item);
            }
            index >>= 1;
        }
        if (used != path.length) revert BadPath();
        return keccak256(abi.encode(tag, count, item));
    }
}

/// @notice Example application pinned to an independently selected bridge and bootstrap.
contract NativeHistoryReader {
    IStateBridge public immutable bridge;
    bytes32 public immutable bootstrap;
    error WrongBootstrap();

    constructor(IStateBridge source, bytes32 pin) {
        if (pin == 0 || source.bootstrap() != pin) revert WrongBootstrap();
        bridge = source;
        bootstrap = pin;
    }

    function _latest() private view returns (FinalizedState memory) {
        if (bridge.bootstrap() != bootstrap) revert WrongBootstrap();
        return bridge.latest();
    }

    /// Returns the confirmed ancestor block root. The caller supplies only a claim about A.
    function ancestry(FinalizedState calldata a, StateFields calldata state, NativeHistory.Proof calldata proof)
        external
        view
        returns (bytes32 blockRoot)
    {
        NativeHistory.ancestry(a, _latest(), state, proof);
        return a.blockRoot;
    }

    function verify(FinalizedState calldata a, StateFields calldata state, bytes calldata witness)
        external
        view
        returns (bool advanced)
    {
        return NativeHistory.verify(a, _latest(), state, witness);
    }

    function inclusion(
        StateFields calldata state,
        NativeHistory.Proof calldata proof,
        NativeHistory.Transaction calldata tx_
    ) external view returns (uint64 nativeTimeMs) {
        return NativeHistory.inclusion(_latest(), state, proof, tx_);
    }
}
