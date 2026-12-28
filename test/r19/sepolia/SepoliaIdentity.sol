// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PostGapReplay} from "../CheckedScheduleFixture.sol";
import {IdentityReader} from "../../../src/r19/IdentityReader.sol";
import {WalletTdhReader} from "../../../src/r19/WalletTdhReader.sol";

/// A finite public replay of synthetic data. No assets or live identity authority.
contract SepoliaIdentityReplay is PostGapReplay {
    // Ordered block roots for slots 432 through 466 of checked-schedule/history.json.
    // Public test keys cannot choose an alternative branch. The ordinary signed
    // replay must still finalize each checkpoint before a reader can use it.
    bytes32 public constant HISTORY = 0xa5c5f994e1abb2e4203cf08b0a8a08962d2467d3cdbf02b8640c46a6ea14b263;
    bytes32[35] private expected;

    constructor(bytes32[35] memory roots)
        PostGapReplay(0xd80d275e45245feee8f7241ed23fcc789f1d1a8c9e2bffb54df50e2357627436, 466)
    {
        if (keccak256(abi.encode(roots)) != HISTORY) revert WrongProfile();
        expected = roots;
    }

    function destinationChain() public pure override returns (uint256) {
        return 11155111;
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

/// Anyone may publish the same two verified historical observations.
/// No claim, wallet authorization or transferable entitlement is issued.
contract SepoliaStandingDemo {
    error WrongExample();

    address public constant TEST_WALLET = 0x5C1300eD5c1b87E373C74c59140477BD23663251;
    uint32 public constant APPLIED_DAY = 20772;
    string public constant LABEL = "6529 synthetic historical replay - no live standing or rights";
    IdentityReader public immutable identities;
    WalletTdhReader public immutable tdh;
    SepoliaIdentityReplay public immutable replay;

    struct Snapshot {
        bytes32 root;
        bytes32 principal;
        int128 nic;
        int128 rep;
        uint64 walletTDH;
        uint64 groupTDH;
        uint64 sourceTime;
        bool meetsNic31;
        bool meetsRep17;
    }

    mapping(uint64 height => Snapshot) private snapshots;
    event Recorded(uint64 indexed height, bytes32 indexed root, int128 nic, int128 rep, uint64 walletTDH);

    constructor(SepoliaIdentityReplay source) {
        if (
            block.chainid != 11155111
                || source.HISTORY() != 0xa5c5f994e1abb2e4203cf08b0a8a08962d2467d3cdbf02b8640c46a6ea14b263
        ) revert WrongExample();
        replay = source;
        identities = new IdentityReader(source, source.NETWORK());
        tdh = new WalletTdhReader(source, source.NETWORK());
    }

    function record(
        bytes32 root,
        uint64 height,
        IdentityReader.Proofs calldata nicProof,
        bytes calldata repProof,
        WalletTdhReader.Proofs calldata daily
    ) external {
        if (block.chainid != 11155111 || (height != 32 && height != 34) || snapshots[height].root != 0) revert WrongExample();
        IdentityReader.Result memory nic = identities.historical(root, height, TEST_WALLET, 2, bytes32(0), nicProof);
        IdentityReader.Result memory rep = identities.historical(
            root,
            height,
            TEST_WALLET,
            1,
            bytes32(type(uint256).max),
            IdentityReader.Proofs(nicProof.binding, nicProof.principal, repProof)
        );
        if (!nic.bound || nic.status != 1 || !nic.present || !rep.present || nic.principal != rep.principal) {
            revert WrongExample();
        }
        WalletTdhReader.Result memory day =
            tdh.historical(WalletTdhReader.Query(root, height, APPLIED_DAY, bytes32(0), TEST_WALLET), daily);
        snapshots[height] = Snapshot(
            root,
            nic.principal,
            nic.total,
            rep.total,
            day.standing.walletTDH,
            day.standing.identityTDH,
            nic.sourceTime,
            nic.total >= 31,
            rep.total >= 17
        );
        emit Recorded(height, root, nic.total, rep.total, day.standing.walletTDH);
    }

    function snapshot(uint64 height) external view returns (Snapshot memory result) {
        result = snapshots[height];
        if (result.root == 0) revert WrongExample();
    }
}
