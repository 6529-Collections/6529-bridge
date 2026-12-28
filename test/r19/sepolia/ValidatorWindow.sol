// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointBls} from "../CheckpointBls.sol";
import {ITrialXmss, TrialXmss} from "./SynchronizedStanding.sol";
import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";

/// Eight local samples from the accelerated six-node test network.
/// Trusts an external pin and all six supplemental signers' local finality reads.
/// Checks proposer signatures and linked finality records. Does not replay
/// native committee votes, execution, fork choice or roster transitions.
contract ValidatorWindow {
    error BadStart();
    error BadRecord();
    error BadSequence();
    error BadLink();
    error BadVote();
    error BadProposer();

    struct Start {
        bytes32 network;
        bytes32 root;
        uint64 epoch;
        uint64 height;
        uint64 zero;
        bytes32[6] ids;
        bytes[6] keys;
    }

    struct Frame {
        bytes record;
        bytes pubkey;
        bytes keyPoint;
        bytes signaturePoint;
        bytes[4] finality;
        bytes shares;
    }

    bytes32 private constant DOMAIN = keccak256("6529.Local.ValidatorWindow.leanXMSS.160.v1");
    ITrialXmss public immutable verifier;
    bytes32 public immutable anchor;
    bytes32 public immutable network;
    uint64 public immutable zero;
    mapping(bytes32 => bool) private proposers;
    bytes[6] private keys;
    bytes32 public latest;
    uint64 public epoch;
    uint64 public height;
    uint32 public rule;
    uint32 public next;

    event Checked(uint64 indexed epoch, bytes32 indexed root, uint64 height, uint32 rule);

    constructor(bytes32 expected, Start memory s, bytes memory init) {
        if (
            expected != keccak256(abi.encode(s)) || s.network == 0 || s.root == 0 || s.epoch == 0 || s.height == 0
                || s.zero == 0
        ) revert BadStart();
        anchor = expected;
        verifier = TrialXmss.deploy(init);
        network = s.network;
        latest = s.root;
        epoch = s.epoch;
        height = s.height;
        zero = s.zero;
        bytes32 prior;
        for (uint256 i; i < 6; ++i) {
            if (s.ids[i] <= prior || s.keys[i].length != 40) revert BadStart();
            bytes32 digest = keccak256(s.keys[i]);
            if (digest == keccak256(new bytes(40))) revert BadStart();
            for (uint256 j; j < i; ++j) {
                if (keccak256(s.keys[j]) == digest) revert BadStart();
            }
            prior = s.ids[i];
            proposers[prior] = true;
            keys[i] = s.keys[i];
        }
    }

    function submit(Frame calldata frame) external {
        TrialXmss.check(verifier);
        bytes calldata r = frame.record;
        if (r.length < 1042 || r.length > 1242) revert BadRecord();
        uint64 e = uint64(bytes8(r[:8]));
        if (next >= 8 || e != epoch + 8) revert BadSequence();
        bytes32 root = bytes32(r[16:48]);
        (uint64 blockHeight, uint32 version) = _proposal(frame, e, root);
        bytes32 cursor = root;
        for (uint64 i; i < 4; ++i) {
            bytes calldata f = StateProof.verify(cursor, hex"0c1a", frame.finality[i]);
            if (f.length != 149 || bytes4(f[:4]) != 0x0c1a0001 || uint64(bytes8(f[85:93])) != e - 2 * (i + 1)) {
                revert BadLink();
            }
            cursor = bytes32(f[93:125]);
        }
        if (cursor != latest) revert BadLink();
        bytes32 digest = keccak256(abi.encode(DOMAIN, block.chainid, address(this), anchor, latest, keccak256(r)));
        _votes(abi.encodePacked(e, digest), frame.shares);
        latest = root;
        height = blockHeight;
        rule = version;
        epoch = e;
        ++next;
        emit Checked(e, root, blockHeight, version);
    }

    function _votes(bytes memory message, bytes calldata shares) private view {
        if (shares.length != 6 * 2264) revert BadVote();
        for (uint256 i; i < 6; ++i) {
            bytes calldata share = shares[2264 * i:2264 * (i + 1)];
            if (uint32(bytes4(share[:4])) != next || !verifier.verify(keys[i], message, share)) revert BadVote();
        }
    }

    function _proposal(Frame calldata frame, uint64 e, bytes32 root) private view returns (uint64, uint32) {
        bytes calldata record = frame.record;
        bytes calldata h = record[48:record.length - 576];
        if (bytes4(h[:4]) != 0x41010001 || h.length != 418 + 25 * uint256(uint32(bytes4(h[318:322])))) {
            revert BadRecord();
        }
        uint64 slot = uint64(bytes8(h[40:48]));
        bytes calldata words = record[record.length - 576:];
        (bytes32 tag, StateFields memory s) = abi.decode(words, (bytes32, StateFields));
        if (
            tag != keccak256("6529.State.v2") || s.networkId != network || s.ruleVersion > 18
                || s.ruleVersion != 1 + slot / 288 || s.epoch != slot / 8 || slot <= (e - 1) * 8 || slot > e * 8
                || s.height <= height || s.height > slot || s.nativeTime != zero + slot * 300000
                || uint64(bytes8(record[8:16])) != s.nativeTime || bytes32(h[4:36]) != network
                || uint32(bytes4(h[36:40])) != s.ruleVersion || uint64(bytes8(h[48:56])) != s.height
        ) revert BadSequence();
        bytes32 state = StateV2.hash(s);
        if (
            state != keccak256(words) || state != bytes32(h[216:248])
                || keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), 1, state, _fields(h))) != root
        ) revert BadRecord();
        bytes32 id = keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(frame.pubkey)));
        if (!proposers[id] || bytes32(h[88:120]) != id) revert BadProposer();
        bytes memory pk = CheckpointBls.key(frame.pubkey, frame.keyPoint);
        bytes32 digest = keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), network, slot, root));
        CheckpointBls.verify(digest, bytes.concat(pk, bytes32(uint256(1))), h[h.length - 96:], frame.signaturePoint);
        return (s.height, s.ruleVersion);
    }

    function _fields(bytes calldata h) private pure returns (bytes32) {
        return keccak256(
            abi.encode(
                keccak256("6529.BlockHeaderFields.v1"),
                bytes32(h[4:36]),
                uint32(bytes4(h[36:40])),
                uint64(bytes8(h[40:48])),
                uint64(bytes8(h[48:56])),
                bytes32(h[56:88]),
                bytes32(h[88:120]),
                keccak256(h[120:216]),
                bytes32(h[248:280]),
                bytes32(h[280:312]),
                uint32(bytes4(h[312:316])),
                uint16(bytes2(h[316:318])),
                keccak256(h[318:h.length - 96])
            )
        );
    }
}
