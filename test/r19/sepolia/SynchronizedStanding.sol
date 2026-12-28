// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {RecoveryReplay, StandingBase} from "./CertifiedStanding.sol";

interface ITrialXmss {
    function verify(bytes calldata key, bytes calldata message, bytes calldata sig) external pure returns (bool);
}

library TrialXmss {
    error WrongVerifier();

    // ethereum/lean-xmss at 85ea0cc29991a8fd3a25fc9ccba0f1282253f468.
    bytes32 private constant INIT = 0x8f05c61bdba488aaf6f4ba20e9956463425bf0d4bd4f3947b3fcde1daea00089;
    bytes32 private constant RUNTIME = 0xd3ac6a26159bcd73f8cca31bc226f7d03d16c3ade23630c7f7f2073e1a85a560;

    function deploy(bytes memory creation) internal returns (ITrialXmss verifier) {
        if (block.chainid != 31337 || keccak256(creation) != INIT) revert WrongVerifier();
        address deployed;
        assembly ("memory-safe") {
            deployed := create(0, add(creation, 32), mload(creation))
        }
        verifier = ITrialXmss(deployed);
        check(verifier);
    }

    function check(ITrialXmss verifier) internal view {
        if (block.chainid != 31337 || address(verifier).codehash != RUNTIME) revert WrongVerifier();
    }
}

/// Local, disposable keys. Each pinned seat has equal weight. Every checkpoint
/// consumes an assigned leaf irrespective of whether a seat participates.
/// The contract can check the index. Only the signer can prevent key reuse.
contract SynchronizedQuorum {
    error WrongRegistry();
    error WrongDuty();
    error WrongQuorum();
    error InvalidShare();

    uint256 private constant SIZE = 2264;
    ITrialXmss public immutable verifier;
    bytes32 public immutable registry;
    uint64 public immutable firstEpoch;
    bytes[6] private keys;

    constructor(bytes memory creation, bytes32 seatRoot, bytes[6] memory publicKeys, bytes32 pin, uint64 start) {
        verifier = TrialXmss.deploy(creation);
        if (seatRoot == 0 || keccak256(abi.encode(seatRoot, publicKeys)) != pin) revert WrongRegistry();
        for (uint256 i; i < 6; ++i) {
            bytes32 h = keccak256(publicKeys[i]);
            if (publicKeys[i].length != 40 || h == keccak256(new bytes(40))) revert WrongRegistry();
            for (uint256 j; j < i; ++j) {
                if (keccak256(publicKeys[j]) == h) revert WrongRegistry();
            }
            keys[i] = publicKeys[i];
        }
        firstEpoch = start;
        registry = pin;
    }

    function quorum(uint64 epoch, bytes32 digest, uint8 mask, bytes calldata shares) external view {
        TrialXmss.check(verifier);
        if (epoch < firstEpoch || epoch - firstEpoch >= 32) revert WrongDuty();
        if (mask >= 64 || shares.length != 5 * SIZE) revert WrongQuorum();
        uint256 count;
        for (uint256 i; i < 6; ++i) {
            count += (mask >> i) & 1;
        }
        if (count != 5) revert WrongQuorum();
        bytes memory message = abi.encodePacked(epoch, digest);
        uint256 offset;
        for (uint256 i; i < 6; ++i) {
            if (((mask >> i) & 1) == 0) continue;
            bytes calldata sig = shares[offset:offset + SIZE];
            if (uint32(bytes4(sig[:4])) != epoch - firstEpoch) revert WrongDuty();
            if (!verifier.verify(keys[i], message, sig)) revert InvalidShare();
            offset += SIZE;
        }
    }
}

/// Uses the same complete BLS replay, application, clock and state checks as
/// CertifiedStanding. Only the additional test signatures change.
contract SynchronizedStanding is StandingBase {
    bytes32 private constant DOMAIN = keccak256("6529.R19.Local.CertifiedStanding.leanXMSS.160.v1");
    // keccak256(abi.encode(orderedIds, weights)) for both fixture days.
    bytes32 private constant SEATS = 0x54e877eaa0b7bf4a2953862d6d112007700071daf6cae5267ca300c8c0317d1f;
    SynchronizedQuorum public immutable verifier;

    constructor(RecoveryReplay source, bytes memory creation, bytes[6] memory publicKeys, bytes32 pin)
        StandingBase(source)
    {
        verifier = new SynchronizedQuorum(creation, SEATS, publicKeys, pin, 218);
    }

    function certify(bytes32 root, bytes32[18] calldata state, uint8 mask, bytes calldata signatures) external {
        (Certificate memory cp, uint64 epoch, bytes32 digest) = _prepare(root, state, DOMAIN, verifier.registry());
        verifier.quorum(epoch, digest, mask, signatures);
        _record(cp, digest);
    }
}
