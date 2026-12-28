// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {SLH} from "./SLH.sol";
import {NativeVotes} from "./NativeVotes.sol";

/// A light client for one candidate rule. The rule uses two slots per
/// epoch, four epochs per day and a single beacon contributor.
/// A quorum attests execution. This client does not re-execute blocks.
abstract contract NativeFinality {
    struct Anchor {
        bytes32 network;
        bytes32 schedule;
        bytes32 nativeRoot;
        bytes32 registry;
        bytes32 roster;
        bytes32 stateRoster;
        bytes32 beacon;
        uint64 time;
        bytes32 issuer;
        address adapter;
    }

    struct Frame {
        bytes32[18] state;
        bytes32 nativeRoot;
        bytes32 registry;
        bytes32 tomorrow;
        bytes32 opening;
        bytes32 outboxCommitment;
        bytes32 proposer;
    }

    struct Checkpoint {
        bytes32 root;
        bytes32 commitment;
        bytes32 registry;
    }

    uint256 internal constant DAY = 86_400_000;
    bytes32 public immutable network;
    bytes32 public immutable schedule;
    bytes32 public immutable domain;
    bytes32 public immutable policy;
    bytes32 public immutable rules;
    uint64 public immutable start;
    uint256 public immutable destination;
    address public immutable adapter;
    bytes32 public immutable issuer;
    bytes32 public tip;
    uint64 public epoch;
    bytes32 public roster;
    bytes32 public stateRoster;
    bytes32 public nextRoster;
    bytes32 public nextStateRoster;
    bytes32 public mix;
    bytes32 public head;
    mapping(uint64 => Checkpoint) public checkpoints;
    mapping(bytes32 => uint256) public staged;

    event Bootstrapped(bytes32 indexed anchor, bytes32 indexed policy, bytes32 indexed roster);
    event VotesChecked(bytes32 indexed candidate, uint256 mask);
    event Advanced(
        uint64 indexed epoch,
        bytes32 indexed tip,
        bytes32 indexed roster,
        bytes32 outbox,
        uint64 signedWeight,
        uint64 totalWeight
    );
    error BadAnchor();
    error WrongFrame();
    error WrongProposer();
    error BadHandover();
    error BadBeacon();
    error WrongChain();

    /// Derive the deployment address and verify the entire initial snapshot
    /// independently. There is no entry point for changing an anchor.
    constructor(Anchor memory a, bytes32 initialTip, bytes32 sourceDomain) {
        if (
            a.network == 0 || a.issuer == 0 || a.adapter == address(0) || a.beacon == 0 || a.roster == 0
                || a.stateRoster == 0 || a.registry == 0 || a.schedule == 0 || a.time % DAY != 0 || a.nativeRoot == 0
        ) revert BadAnchor();
        destination = block.chainid;
        network = a.network;
        start = a.time;
        schedule = a.schedule;
        adapter = a.adapter;
        issuer = a.issuer;
        domain = sourceDomain;
        policy = keccak256(abi.encode(keccak256("6529.PQOutboxPolicy.v1"), domain, adapter, a.issuer));
        rules = keccak256(abi.encode(keccak256("6529.PQAdjacent.SLH-DSA-SHA2-128s.v1"), schedule, policy));
        roster = a.roster;
        stateRoster = a.stateRoster;
        head = a.beacon;
        mix = keccak256(abi.encode(keccak256("6529.PQSeed.v1"), network, heads(head)));
        tip = keccak256(abi.encode(keccak256("6529.PQAnchor.v1"), rules, a.nativeRoot, a.registry, roster, mix));
        if (tip != initialTip) revert BadAnchor();
        emit Bootstrapped(initialTip, policy, roster);
    }

    function heads(bytes32 opening) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.PQHeads.v1"), uint256(1), opening));
    }

    function candidate(Frame calldata f, bytes calldata rows)
        internal
        view
        returns (bytes32 digest, bytes32 authority, bytes32 newMix)
    {
        if (block.chainid != destination) revert WrongChain();
        uint64 e = epoch + 1;
        bool rollover = e % 4 == 0;
        authority = rollover ? nextRoster : roster;
        if (authority == 0) revert BadHandover();
        NativeVotes.checkRoot(rows, authority);
        bytes32[18] calldata s = f.state;
        if (
            s[0] != keccak256("6529.State.v2") || s[1] != network || uint256(s[2]) != 1 || uint256(s[3]) != e
                || uint256(s[4]) != start + e * (DAY / 4) || uint256(s[5]) != e || s[17] != schedule
                || f.nativeRoot == 0 || f.registry == 0 || f.outboxCommitment == 0
        ) revert WrongFrame();
        if (s[12] != (rollover ? nextStateRoster : stateRoster)) revert BadHandover();
        if (e % 4 >= 2) {
            if (f.tomorrow == 0 || s[13] == 0 || uint256(s[14]) != (uint256(e) / 4 + 1) * 8) revert BadHandover();
            if (e % 4 == 3 && (nextRoster != f.tomorrow || nextStateRoster != s[13])) revert BadHandover();
        } else if (s[13] != 0 || s[14] != 0 || f.tomorrow != 0) {
            revert BadHandover();
        }
        if (f.opening == 0 || keccak256(abi.encode(keccak256("6529.PQLink.v1"), f.opening)) != head) {
            revert BadBeacon();
        }
        newMix = keccak256(abi.encode(keccak256("6529.PQMix.v1"), mix, e, heads(f.opening)));
        bytes32 target = keccak256(
            abi.encode(
                keccak256("6529.PQTransition.v1"),
                f.nativeRoot,
                keccak256(abi.encode(s)),
                f.registry,
                f.tomorrow,
                newMix,
                f.outboxCommitment,
                f.proposer
            )
        );
        digest = sha256(abi.encodePacked("6529.PQVote.v1", hex"0001", network, rules, e, authority, epoch, tip, target));
    }

    /// Batch verification costs one SLH verification per supplied signature.
    /// Partial progress for one digest conveys no authority over another.
    function stage(Frame calldata f, bytes calldata rows, bytes calldata entries) external {
        (bytes32 digest,,) = candidate(f, rows);
        staged[digest] |= NativeVotes.batch(digest, rows, entries);
        emit VotesChecked(digest, staged[digest]);
    }

    /// Pass the exact PNC1 entries after the 198-byte header, or an empty
    /// byte string to finalize an already staged quorum.
    function advance(Frame calldata f, bytes calldata rows, bytes calldata entries, bytes calldata proposal) external {
        (bytes32 digest, bytes32 authority, bytes32 newMix) = candidate(f, rows);
        uint256 mask = staged[digest];
        if (entries.length != 0) mask |= NativeVotes.batch(digest, rows, entries);
        uint64 e = epoch + 1;
        bytes32 draw = keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, uint256(e) * 2, mix));
        NativeVotes.Tally memory t = NativeVotes.tally(rows, mask, draw);
        if (
            t.proposer != f.proposer
                || !SLH.verify(t.key, keccak256(abi.encode(keccak256("6529.PQProposal.v1"), digest)), proposal)
        ) {
            revert WrongProposer();
        }
        delete staged[digest];
        tip = digest;
        epoch = e;
        roster = authority;
        stateRoster = f.state[12];
        nextRoster = f.tomorrow;
        nextStateRoster = f.state[13];
        mix = newMix;
        head = f.opening;
        checkpoints[e] = Checkpoint(f.state[15], f.outboxCommitment, f.registry);
        emit Advanced(e, digest, authority, f.state[15], t.signed, t.total);
    }
}
