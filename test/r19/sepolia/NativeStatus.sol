// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "../compact/CompactLink.sol";
import {LinkProofs} from "../compact/LinkProofs.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {StateFacts} from "../state/StateFacts.sol";
import {WalletTdhReader as Tdh} from "../../../src/r19/WalletTdhReader.sol";

/// Finite replay for a single synthetic network. The extra endpoint check
/// prevents this recorded trial from turning into a live authority. The
/// complete native proof still has to pass. No transfer or reward path.
contract SepoliaNativeReplay is CompactLink {
    bytes32 internal constant START = 0xae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1;
    bytes32 public constant END = 0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0;

    constructor(Start memory start, Point memory initial, LinkProofs helper)
        CompactLink(START, start, initial, helper)
    {}

    function _destination() internal pure override returns (uint256) {
        return 11155111;
    }

    function advance(bytes calldata evidence) public override returns (FinalizedState memory result) {
        result = super.advance(evidence);
        if (result.blockRoot != END || result.height != 1855 || result.epoch != 232) revert BadSequence();
    }
}

/// One permanent observation about a synthetic historical checkpoint.
/// No expiry, permission, wallet authentication, benefit or spending.
contract NativeStatus {
    error WrongPilot();
    error AlreadyStored();
    error MissingFact();

    bytes32 private constant PIN = 0xae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1;
    bytes32 private constant END = 0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0;
    bytes32 private constant DOMAIN = keccak256("6529.RecordedStatus.v1");
    address public constant SUBJECT = address(bytes20(hex"940a0704c52a8f434ac3bf7fa23e2135d8747c59"));

    struct Evidence {
        bytes[2] identity;
        bytes nic;
        bytes rep;
        bytes art;
        Tdh.Proofs daily;
    }

    struct Observation {
        bytes32 principal;
        int128 nic;
        int128 rep;
        int128 art;
        uint32 cycle;
        uint64 walletTdh;
        uint64 identityTdh;
    }

    SepoliaNativeReplay public immutable source;
    StateFacts public immutable reader;
    bytes32 public digest;
    event Recorded(bytes32 indexed root, bytes32 indexed digest, address indexed wallet, Observation value);

    constructor(SepoliaNativeReplay verified) {
        if (block.chainid != 11155111 || verified.bootstrap() != PIN || verified.END() != END) revert WrongPilot();
        source = verified;
        reader = new StateFacts(verified, PIN);
    }

    function _rating(bytes32 principal, uint8 matter, bytes32 category, bytes calldata proof)
        private
        view
        returns (int128 value)
    {
        bool present;
        (value,, present) = reader.rating(END, principal, matter, category, proof);
        if (!present) revert MissingFact();
    }

    function read(Evidence calldata proof) public view returns (Observation memory value) {
        if (block.chainid != 11155111 || source.bootstrap() != PIN || source.latest().blockRoot != END) {
            revert WrongPilot();
        }
        bool bound;
        (value.principal, bound) = reader.identity(END, SUBJECT, proof.identity);
        if (!bound) revert MissingFact();
        value.nic = _rating(value.principal, 2, 0, proof.nic);
        value.rep = _rating(value.principal, 1, bytes32(type(uint256).max), proof.rep);
        bytes32 category = keccak256(abi.encode(keccak256("6529.RepCategory.v1"), keccak256("art")));
        value.art = _rating(value.principal, 1, category, proof.art);
        Tdh.Standing memory standing;
        (value.cycle,, standing) = reader.walletTdh(END, SUBJECT, proof.daily);
        value.walletTdh = standing.walletTDH;
        value.identityTdh = standing.identityTDH;
    }

    /// Anyone may supply the missing native update. If a different sender
    /// has already advanced the verifier, submit an empty update instead.
    function record(bytes calldata update, Evidence calldata proof) external returns (bytes32) {
        if (digest != 0) revert AlreadyStored();
        if (update.length != 0) source.advance(update);
        Observation memory value = read(proof);
        digest = keccak256(abi.encode(DOMAIN, block.chainid, address(this), address(source), PIN, END, SUBJECT, value));
        emit Recorded(END, digest, SUBJECT, value);
        return digest;
    }
}
