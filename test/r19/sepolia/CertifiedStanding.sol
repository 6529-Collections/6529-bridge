// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PostGapReplay} from "../CheckedScheduleFixture.sol";
import {CheckpointReplay} from "../CheckpointReplay.sol";
import {IdentityReader} from "../../../src/r19/IdentityReader.sol";
import {WalletTdhReader} from "../../../src/r19/WalletTdhReader.sol";
import {HashCheckpoint} from "./HashCheckpoint.sol";

/// Rebuild the recovery run on a private EVM with no designated submitter.
/// The public test keys have no authority to select a different branch.
contract RecoveryReplay is PostGapReplay {
    bytes32 public constant HISTORY = 0xead9a6f87db7ea61653dbf80125ead292f87377f6b6b911e44e6ced1b255ba2b;
    bytes32[47] private expected;

    constructor(bytes32[47] memory roots)
        PostGapReplay(0xd80d275e45245feee8f7241ed23fcc789f1d1a8c9e2bffb54df50e2357627436, 478)
    {
        if (keccak256(abi.encode(roots)) != HISTORY) revert WrongProfile();
        expected = roots;
    }

    function checkBranch(uint64 slot, bytes32 root) internal view override {
        if (expected[slot - 432] != root) revert WrongHeader();
    }

    function relayBatch(Frame[] calldata frames) external {
        if (frames.length == 0 || frames.length > 6) revert WrongProfile();
        for (uint256 i; i < frames.length; ++i) {
            relay(frames[i]);
        }
    }
}

/// Local comparison of two reading policies over one verified record.
/// Requires both the BLS feed and a hash certificate for exactly its tip.
/// The caller must independently check destination finality and wall time.
abstract contract StandingBase {
    error WrongProfile();
    error WrongCheckpoint();
    error Unavailable();
    error FutureCheckpoint();
    error Expired();
    error AlreadyRecorded();
    error InvalidStanding();

    bytes32 private constant DAY_A = 0x7036b5b55ce77fc0a76f2b9c3813e7786a18b8943a165b8e74c75ad71e541844;
    bytes32 private constant DAY_B = 0xc018982eb50babc5a4cf757a5d8783444624107048a84ef5c37f89db683ef04f;
    address public constant WALLET = 0x5C1300eD5c1b87E373C74c59140477BD23663251;
    uint64 public constant START = 1798022736;
    uint32 public constant TDH_DAY = 20772;
    uint64 public constant LONG_WINDOW = 1800;
    uint64 public constant SHORT_WINDOW = 180;
    RecoveryReplay public immutable feed;
    IdentityReader public immutable identities;
    WalletTdhReader public immutable daily;

    struct Certificate {
        bytes32 root;
        uint64 height;
        uint64 scheduled;
        uint64 certifiedBlock;
    }

    struct Ratings {
        Certificate checkpoint;
        bytes32 principal;
        int128 nic;
        int128 rep;
        uint64 observedBlock;
    }

    // The fixture's applied day has a zero boundary. Keep that opening
    // available for history, never as evidence of a current TDH balance.
    struct Observation {
        Ratings ratings;
        uint64 appliedWalletTDH;
        uint64 dayBoundary;
    }

    Certificate public latestCertificate;
    mapping(bytes32 root => Observation) private facts;

    event Certified(bytes32 indexed root, uint64 indexed height, bytes32 digest);
    event Observed(bytes32 indexed root, bytes32 indexed principal, int128 nic, int128 rep, uint64 walletTDH);

    constructor(RecoveryReplay source) {
        if (
            block.chainid != 31337 || source.destinationChain() != block.chainid
                || source.HISTORY() != 0xead9a6f87db7ea61653dbf80125ead292f87377f6b6b911e44e6ced1b255ba2b
        ) revert WrongProfile();
        feed = source;
        identities = new IdentityReader(source, source.NETWORK());
        daily = new WalletTdhReader(source, source.NETWORK());
    }

    function _prepare(bytes32 root, bytes32[18] calldata state, bytes32 domain, bytes32 registry)
        internal
        view
        returns (Certificate memory cp, uint64 epoch, bytes32 digest)
    {
        if (block.chainid != 31337) revert WrongProfile();
        bytes32 tip;
        (epoch, tip) = feed.finalized();
        if (tip != root || root == 0) revert WrongCheckpoint();
        CheckpointReplay.Observation memory o = feed.details(root);
        if (o.height <= latestCertificate.height) revert AlreadyRecorded();
        if (o.version != 19 || o.commitment != keccak256(abi.encode(state))) revert WrongCheckpoint();
        uint64 day = o.nativeTime / 86400000;
        if ((day != 20787 && day != 20788) || state[12] != (day == 20787 ? DAY_A : DAY_B)) revert WrongProfile();
        // The pinned replay checked whole hours, one block per slot, starting
        // at height 8 in slot 432. Never use relay time to renew this clock.
        uint64 scheduled = START + (o.height - 8) * 8;
        _fresh(scheduled, LONG_WINDOW);
        digest = keccak256(
            abi.encode(
                domain,
                block.chainid,
                address(feed),
                address(this),
                feed.NETWORK(),
                feed.SCHEDULE(),
                state[12],
                registry,
                epoch,
                root,
                o.height,
                o.nativeTime,
                o.commitment
            )
        );
        cp = Certificate(root, o.height, scheduled, uint64(block.number));
    }

    function _record(Certificate memory cp, bytes32 digest) internal {
        latestCertificate = cp;
        emit Certified(cp.root, cp.height, digest);
    }

    function _current() private view returns (Certificate memory cp) {
        if (block.chainid != 31337) revert WrongProfile();
        cp = latestCertificate;
        if (cp.root == 0 || cp.root != feed.latest(feed.NETWORK())) revert Unavailable();
    }

    function _fresh(uint64 scheduled, uint64 limit) private view {
        if (block.timestamp < scheduled) revert FutureCheckpoint();
        if (block.timestamp - scheduled > limit) revert Expired();
    }

    function observe(
        bytes32 root,
        IdentityReader.Proofs calldata nicProof,
        bytes calldata repProof,
        WalletTdhReader.Proofs calldata tdhProof
    ) external {
        Certificate memory cp = _current();
        if (root != cp.root) revert WrongCheckpoint();
        if (facts[root].ratings.observedBlock != 0) revert AlreadyRecorded();
        _fresh(cp.scheduled, LONG_WINDOW);
        IdentityReader.Result memory nic = identities.historical(root, cp.height, WALLET, 2, bytes32(0), nicProof);
        IdentityReader.Result memory rep = identities.historical(
            root,
            cp.height,
            WALLET,
            1,
            bytes32(type(uint256).max),
            IdentityReader.Proofs(nicProof.binding, nicProof.principal, repProof)
        );
        if (!nic.bound || nic.status != 1 || !nic.present || !rep.present || nic.principal != rep.principal) {
            revert InvalidStanding();
        }
        WalletTdhReader.Result memory day =
            daily.historical(WalletTdhReader.Query(root, cp.height, TDH_DAY, bytes32(0), WALLET), tdhProof);
        facts[root] = Observation(
            Ratings(cp, nic.principal, nic.total, rep.total, uint64(block.number)), day.standing.walletTDH, day.boundary
        );
        emit Observed(root, nic.principal, nic.total, rep.total, day.standing.walletTDH);
    }

    /// Historical evidence only. The applied TDH day has its own boundary.
    function historical(bytes32 root) public view returns (Observation memory result) {
        if (block.chainid != 31337) revert WrongProfile();
        result = facts[root];
        if (result.ratings.observedBlock == 0) revert Unavailable();
    }

    /// Two fixed experiment windows. Neither authorizes spending or voting.
    function atTip(uint64 window) external view returns (Ratings memory result) {
        if (window != SHORT_WINDOW && window != LONG_WINDOW) revert WrongProfile();
        Certificate memory cp = _current();
        _fresh(cp.scheduled, window);
        return historical(cp.root).ratings;
    }
}

contract CertifiedStanding is StandingBase {
    bytes32 private constant DOMAIN = keccak256("6529.R19.Local.CertifiedStanding.SLH-DSA-SHA2-128s.v1");
    bytes32 private constant REGISTRY = 0x4cd0face42d385f5fb0ac7732140cd762219d9e6cf486b775973a16f71eaa98b;
    HashCheckpoint public immutable verifier;

    struct Shares {
        bytes32[6] ids;
        bytes32[6] keys;
        uint8 mask;
        bytes signatures;
    }

    constructor(RecoveryReplay source) StandingBase(source) {
        verifier = new HashCheckpoint();
    }

    function certify(bytes32 root, bytes32[18] calldata state, Shares calldata shares) external {
        (Certificate memory cp,, bytes32 digest) = _prepare(root, state, DOMAIN, REGISTRY);
        verifier.quorum(digest, shares.ids, shares.keys, shares.mask, shares.signatures);
        _record(cp, digest);
    }
}
