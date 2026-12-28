// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox} from "../../../src/Outbox.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {WalletTdhReader} from "../../../src/r19/WalletTdhReader.sol";

interface INativeSource {
    function bootstrap() external view returns (bytes32);
    function latest()
        external
        view
        returns (bytes32 root, uint64 epoch, uint64 slot, uint64 height, uint32 rule, uint64 nativeTime);
}

/// Application facts at the native verifier's latest finalized checkpoint.
/// The application pins both the source and its bootstrap. No relayer or
/// supplemental signer can supply a root. Native time is in scaled devnet
/// milliseconds. Neither expiry nor authorization is inferred from a read.
contract NativeStanding {
    error WrongSource();
    error Unavailable();
    error WrongCheckpoint();
    error WrongDay();
    error WrongWallet();
    error WrongIdentity();
    error WrongRating();
    error UnsupportedRule();

    // The block network can differ from chain-tx::ids::DAILY_NETWORK_ID.
    bytes32 private constant DAILY_NETWORK = 0x25e6b17a932ef0ac9ee3d4931c7fa43f6a90758493f8939617d28dbfe043a070;
    bytes32 private constant CYCLE = keccak256("6529.TdhCycleRoot.v1");
    bytes32 private constant LEAF = keccak256("6529.TdhWalletLeaf.v1");
    bytes32 private constant LIST = keccak256("6529.TdhWalletRoot.v1");

    INativeSource public immutable source;
    bytes32 public immutable expectedPin;

    struct Opening {
        WalletTdhReader.Standing standing;
        uint32 index;
        bytes32[] siblings;
    }

    struct Checkpoint {
        bytes32 root;
        uint64 slot;
        uint64 height;
        uint32 rule;
        uint64 nativeTime;
    }

    constructor(INativeSource nativeSource, bytes32 pin) {
        if (
            block.chainid != 31337 || address(nativeSource).code.length == 0 || pin == 0
                || nativeSource.bootstrap() != pin
        ) {
            revert WrongSource();
        }
        source = nativeSource;
        expectedPin = pin;
    }

    function _checkpoint() private view returns (Checkpoint memory c) {
        if (block.chainid != 31337 || source.bootstrap() != expectedPin) revert WrongSource();
        uint64 epoch;
        (c.root, epoch, c.slot, c.height, c.rule, c.nativeTime) = source.latest();
        if (c.root == 0 || epoch == 0 || c.height == 0) revert Unavailable();
        if (c.rule == 0 || c.rule > 18) revert UnsupportedRule();
        // An empty epoch start can finalize an earlier block.
        if (c.height > c.slot || c.slot > uint256(epoch) * 8 || c.nativeTime == 0) revert WrongCheckpoint();
    }

    function _first(Checkpoint memory c, bytes memory key, bytes calldata proof)
        private
        pure
        returns (bytes calldata v)
    {
        v = StateProof.verify(c.root, key, proof);
        // All further paths must open this exact block, including its StateFields.
        bytes calldata f = proof[38:98];
        if (
            bytes32(f[:32]) == 0 || uint32(bytes4(f[32:36])) != c.rule || uint64(bytes8(f[36:44])) != c.height
                || uint64(bytes8(f[44:52])) != c.nativeTime || uint64(bytes8(f[52:60])) != c.slot / 8
        ) revert WrongCheckpoint();
    }

    /// Meta and TdhDay must both open under the accepted root. Identity TDH
    /// here belongs to the daily consolidation, not the current principal.
    /// authStatus is 0 if omitted, 1 for proven absence, 2 for a stored
    /// ValidatorAuth for this address account. Its weight is separate from TDH.
    function walletAtLatest(address wallet, bytes[3] calldata values, Opening calldata opening)
        external
        view
        returns (
            uint32 cycle,
            uint64 walletTdh,
            uint64 identityTdh,
            uint32 weightDay,
            uint64 votingWeight,
            uint8 authStatus
        )
    {
        Checkpoint memory c = _checkpoint();
        bytes calldata meta = _first(c, hex"0001", values[0]);
        if (meta.length == 0) revert Unavailable();
        if (meta.length != 8 || bytes4(meta[:4]) != 0x00010001) revert WrongDay();
        cycle = uint32(bytes4(meta[4:]));
        if (cycle == 0) revert Unavailable();
        bytes calldata d = StateProof.verify(c.root, abi.encodePacked(hex"0d03", cycle), values[1]);
        if (d.length == 0) revert Unavailable();
        if (
            d.length != 284 || bytes4(d[:4]) != 0x0d030001 || uint64(bytes8(d[4:12])) != uint64(cycle) * 1 days
                || _cycleRoot(cycle, d) != bytes32(values[0][194:226])
        ) revert WrongDay();

        uint32 count = uint32(bytes4(d[124:128]));
        bytes32 leaf = keccak256(abi.encode(LEAF, wallet, opening.standing));
        if (
            opening.standing.walletCount == 0 || opening.index >= count
                || Outbox.openClass(LIST, leaf, opening.index, count, opening.siblings) != bytes32(d[92:124])
        ) revert WrongWallet();
        walletTdh = opening.standing.walletTDH;
        identityTdh = opening.standing.identityTDH;
        if (values[2].length == 0) return (cycle, walletTdh, identityTdh, 0, 0, 0);
        bytes calldata v = StateProof.verify(c.root, abi.encodePacked(hex"0c12", bytes12(0), wallet), values[2]);
        if (v.length == 0) return (cycle, walletTdh, identityTdh, 0, 0, 1);
        if (v.length != 102 || bytes4(v[:4]) != 0x0c120001 || address(bytes20(v[16:36])) != wallet) {
            revert WrongWallet();
        }
        weightDay = uint32(bytes4(v[82:86]));
        votingWeight = uint64(bytes8(v[74:82]));
        authStatus = 2;
    }

    // StateProof v1 places the export hash 156 bytes into its fields at byte 38.
    // TdhDay's first 172 payload bytes reconstruct chain-exec's cycle root.
    function _cycleRoot(uint32 cycle, bytes calldata d) private pure returns (bytes32) {
        return keccak256(
            abi.encode(
                CYCLE,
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

    /// Only active, imported people under the two exercised identity rules.
    /// A stored zero has present=true. Only a verified empty path can report
    /// an unbound wallet or a bound principal without a stored NIC total.
    function nicAtLatest(address wallet, bytes[3] calldata values)
        external
        view
        returns (bytes32 principal, int128 nic, uint64 raters, bool bound, bool present)
    {
        Checkpoint memory c = _checkpoint();
        if (c.rule != 6 && c.rule != 7) revert UnsupportedRule();
        bytes calldata b = _first(c, abi.encodePacked(hex"0102", wallet), values[0]);
        if (b.length == 0) {
            if (values[1].length != 0 || values[2].length != 0) revert WrongIdentity();
            return (0, 0, 0, false, false);
        }
        // chain-exec::import::identities uses VIA_IMPORTED=7, zero cid and boundCycle.
        if (
            b.length != 74 || bytes4(b[:4]) != 0x01020001 || b[36] != 0x07 || bytes32(b[37:69]) != 0
                || uint32(bytes4(b[69:73])) != 0
        ) revert WrongIdentity();
        principal = bytes32(b[4:36]);
        if (principal == 0) revert WrongIdentity();
        _active(StateProof.verify(c.root, abi.encodePacked(hex"0101", principal), values[1]), uint8(b[73]));
        bound = true;
        bytes calldata total =
            StateProof.verify(c.root, abi.encodePacked(hex"070401", principal, uint8(2), bytes32(0)), values[2]);
        if (total.length == 0) return (principal, 0, 0, true, false);
        if (total.length != 28 || bytes4(total[:4]) != 0x07040001) revert WrongRating();
        nic = int128(uint128(bytes16(total[4:20])));
        raters = uint64(bytes8(total[20:28]));
        present = true;
    }

    function _active(bytes calldata p, uint8 index) private pure {
        // Principal v1, kind PERSON, status ACTIVE. No merge destination.
        if (p.length < 60 || bytes6(p[:6]) != 0x010100010101) revert WrongIdentity();
        uint256 size = uint32(bytes4(p[34:38]));
        if (size > 15 || p.length < 60 + size || index >= uint8(p[50 + size]) || p[55 + size] != 0) {
            revert WrongIdentity();
        }
        uint256 aliases = uint32(bytes4(p[56 + size:60 + size]));
        if (aliases > 8 || p.length != 60 + size + aliases * 32) revert WrongIdentity();
    }
}
