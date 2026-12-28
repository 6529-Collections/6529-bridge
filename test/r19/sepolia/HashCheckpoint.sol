// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {SLH} from "../../../src/SLH.sol";
import {CheckpointReplay} from "../CheckpointReplay.sol";
import {FreshNic} from "./FreshNic.sol";

/// Read-only rehearsal for the two fixed six-member test rosters.
/// The public test keys carry no authority outside this experiment.
contract HashCheckpoint {
    error WrongProfile();
    error NoQuorum();
    error InvalidSignature();

    bytes32 constant DOMAIN = keccak256("6529.R19.Sepolia.Shadow.SLH-DSA-SHA2-128s.v1");
    bytes32 constant REGISTRY = 0x4cd0face42d385f5fb0ac7732140cd762219d9e6cf486b775973a16f71eaa98b;
    bytes32 constant SCHEDULE = 0xd80d275e45245feee8f7241ed23fcc789f1d1a8c9e2bffb54df50e2357627436;
    bytes32 constant DAY_A = 0x7036b5b55ce77fc0a76f2b9c3813e7786a18b8943a165b8e74c75ad71e541844;
    bytes32 constant DAY_B = 0xc018982eb50babc5a4cf757a5d8783444624107048a84ef5c37f89db683ef04f;
    address constant APP = 0xdabc784acF30035A23aEAa9f52E69Ac4C42eD3F0;
    address constant FEED = 0xeE9007523e856838716B1625321C1d615b003047;

    // Only the fixed registry, with each member active and weighted 90000.
    // Exactly five signatures in increasing seat order fit one creation call.
    function quorum(bytes32 digest, bytes32[6] calldata ids, bytes32[6] calldata keys, uint8 mask, bytes calldata sigs)
        public
        view
    {
        uint64[6] memory weights = [uint64(90000), 90000, 90000, 90000, 90000, 90000];
        if (keccak256(abi.encode(ids, keys, weights)) != REGISTRY) revert WrongProfile();
        // Reject the wrong seat count before checking any signature.
        if (mask >= 64 || sigs.length != 5 * 7856) revert NoQuorum();
        uint256 seats;
        for (uint256 i; i < 6; ++i) {
            seats += (mask >> i) & 1;
        }
        if (seats != 5) revert NoQuorum();
        uint256 offset;
        for (uint256 i; i < 6; ++i) {
            if (((mask >> i) & 1) == 0) continue;
            if (!SLH.verify(keys[i], digest, sigs[offset:offset + 7856])) revert InvalidSignature();
            offset += 7856;
        }
    }

    function read(bytes32[6] calldata ids, bytes32[6] calldata keys, uint8 mask, bytes calldata sigs)
        external
        view
        returns (bytes32 digest, bytes32 root, uint64 height, int128 nic, bool eligible)
    {
        FreshNic app = FreshNic(APP);
        if (block.chainid != 11155111 || address(app.feed()) != FEED) revert WrongProfile();
        (height, nic, eligible) = app.atTip();
        root = app.lastRoot();
        CheckpointReplay feed = CheckpointReplay(FEED);
        (uint64 epoch, bytes32 finalRoot) = feed.finalized();
        CheckpointReplay.Observation memory o = feed.details(root);
        if (root != finalRoot || height != o.height || o.version != 19 || feed.SCHEDULE() != SCHEDULE) {
            revert WrongProfile();
        }
        uint64 day = o.nativeTime / 86400000;
        if (day != 20787 && day != 20788) revert WrongProfile();
        digest = keccak256(
            abi.encode(
                DOMAIN,
                block.chainid,
                FEED,
                APP,
                feed.NETWORK(),
                SCHEDULE,
                day == 20787 ? DAY_A : DAY_B,
                REGISTRY,
                epoch,
                root,
                height,
                o.nativeTime,
                o.commitment
            )
        );
        quorum(digest, ids, keys, mask, sigs);
    }
}

/// Submit only as a contract-creation eth_call. The return data is an
/// observation for this one RPC call. There is no persistent verifier.
contract SimulateHashRead {
    constructor(bytes32[6] memory ids, bytes32[6] memory keys, uint8 mask, bytes memory sigs) {
        (bytes32 digest, bytes32 root, uint64 height, int128 nic, bool eligible) =
            (new HashCheckpoint()).read(ids, keys, mask, sigs);
        bytes memory result = abi.encode(digest, root, height, nic, eligible);
        assembly ("memory-safe") {
            return(add(result, 32), mload(result))
        }
    }
}
