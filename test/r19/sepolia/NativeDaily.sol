// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointBls} from "../CheckpointBls.sol";
import {DailySynchronized} from "./DailySynchronized.sol";
import {DailyProof} from "./DailyWallet.sol";
import {TrialXmss, ITrialXmss} from "./SynchronizedStanding.sol";

/// Local eight-day experiment. Start from one authenticated synthetic
/// certificate and six fixed pairs of keys. Future results are unknown.
/// Native registration, wallet authorizations and possession checks happen
/// outside this contract. No roster changes, catch-up override or payment.
contract NativeDaily {
    error WrongAnchor();
    error WrongKeys();
    error WrongDay();
    error WrongDuty();
    error InvalidShare();

    uint64 private constant FIRST = 20749;
    uint256 private constant SIZE = 2264;
    bytes32 private constant DOMAIN = keccak256("6529.Local.HybridDaily.leanXMSS.160.v1");
    bytes32 private constant VOTE = keccak256("6529.TdhVote.v1");
    bytes32 private constant KEY = keccak256("6529.KeyId.v1");
    // This synthetic network uses a single source group. It does not read real Ethereum.
    uint8 private constant SOURCE_CLASS = 2;
    ITrialXmss public immutable verifier;
    bytes32 public immutable anchor;
    bytes32 public immutable network;
    bytes32 public immutable tdhRule;
    bytes32 private immutable committee;
    bytes32 private immutable identities;
    bytes[6] private keys;

    bytes32 public lastCycle;
    bytes32 public latest;
    uint64 public nextDay = FIRST;

    struct Start {
        bytes32 network;
        bytes32 prior;
        bytes32 tdhRule;
        bytes32 blsKeysHash;
        bytes32[6] ids;
        bytes[6] keys;
    }

    struct Vote {
        bytes pubkeys;
        bytes points;
        bytes aggregate;
        bytes affine;
        bytes signatures;
    }

    event Accepted(uint64 indexed day, bytes32 indexed cycleRoot, bytes32 indexed dayHash, bytes32 walletRoot);

    constructor(bytes32 pin, Start memory start, bytes memory creation) {
        if (
            start.network == 0 || start.prior == 0 || start.tdhRule == 0 || start.blsKeysHash == 0
                || keccak256(abi.encode(FIRST, start)) != pin
        ) revert WrongAnchor();
        verifier = TrialXmss.deploy(creation);
        for (uint256 i; i < 6; ++i) {
            if (start.ids[i] == 0 || (i > 0 && start.ids[i] <= start.ids[i - 1])) revert WrongKeys();
            bytes32 h = keccak256(start.keys[i]);
            if (start.keys[i].length != 40 || h == keccak256(new bytes(40))) revert WrongKeys();
            for (uint256 j; j < i; ++j) {
                if (keccak256(start.keys[j]) == h) revert WrongKeys();
            }
            keys[i] = start.keys[i];
        }
        anchor = pin;
        network = start.network;
        lastCycle = start.prior;
        tdhRule = start.tdhRule;
        committee = start.blsKeysHash;
        identities = keccak256(abi.encode(start.ids));
    }

    /// All six registered BLS keys must have voted for this exact cycle.
    /// Every corresponding hash key must also certify its assigned day.
    /// No smaller set can qualify by reporting different weights.
    function submit(DailySynchronized.Day calldata d, DailyProof.Header calldata h, Vote calldata v) external {
        TrialXmss.check(verifier);
        if (
            d.day != nextDay || d.day >= FIRST + 8 || d.basis != lastCycle || d.cycle == 0 || d.roster == 0
                || d.boundary != d.day * 1 days || h.tdhRuleId != tdhRule
        ) revert WrongDay();
        DailyProof.checkHeader(network, d, h);
        uint256 total;
        for (uint256 i; i < 6; ++i) {
            if (d.weights[i] == 0) revert WrongDay();
            total += d.weights[i];
        }
        if (total != d.totalWeight) revert WrongDay();
        _native(d, v);
        bytes32 result = keccak256(abi.encode(d));
        _supplement(d.day, d.basis, result, v.signatures);
        lastCycle = d.cycle;
        latest = result;
        nextDay = d.day + 1;
        emit Accepted(d.day, d.cycle, result, d.walletRoot);
    }

    function _native(DailySynchronized.Day calldata d, Vote calldata v) private view {
        if (v.pubkeys.length != 288 || v.points.length != 576 || keccak256(v.pubkeys) != committee) revert WrongKeys();
        bytes memory group;
        bytes32[6] memory ids;
        for (uint256 i; i < 6; ++i) {
            bytes calldata key = v.pubkeys[48 * i:48 * (i + 1)];
            ids[i] = sha256(abi.encodePacked(keccak256(abi.encode(KEY, uint8(4), keccak256(key)))));
            bytes memory point = CheckpointBls.key(key, v.points[96 * i:96 * (i + 1)]);
            group = bytes.concat(group, point, bytes32(uint256(1)));
        }
        if (keccak256(abi.encode(ids)) != identities) revert WrongKeys();
        bytes32 digest = keccak256(abi.encode(VOTE, network, uint32(d.day), d.cycle, SOURCE_CLASS));
        CheckpointBls.verify(digest, group, v.aggregate, v.affine);
    }

    function _supplement(uint64 day, bytes32 previous, bytes32 result, bytes calldata sigs) private view {
        if (sigs.length != 6 * SIZE) revert WrongDuty();
        bytes32 digest = keccak256(abi.encode(DOMAIN, block.chainid, address(this), anchor, previous, result));
        bytes memory message = abi.encodePacked(day, digest);
        for (uint256 i; i < 6; ++i) {
            bytes calldata sig = sigs[SIZE * i:SIZE * (i + 1)];
            if (uint32(bytes4(sig[:4])) != day - FIRST) revert WrongDuty();
            if (!verifier.verify(keys[i], message, sig)) revert InvalidShare();
        }
    }
}
