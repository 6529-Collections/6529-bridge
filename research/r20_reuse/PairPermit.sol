// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Observation} from "../r20/FinalizedArchive.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";

interface IBoundArchive {
    function latest() external view returns (FinalizedState memory);
    function authorized(uint32 day) external view returns (bytes32);
    function effectiveRule(uint64 slot) external view returns (uint32, bytes32);
    function observation(bytes32 root) external view returns (bytes32);
}

/// Stateless helper for the bounded 300 s, eight-slot epoch test network.
/// It reads its caller. Only the independently pinned native verifier can
/// use the result when installing a set. This contract stores no authority.
contract PairPermit {
    error MissingAuthority();
    error InvalidPlan();
    error InvalidRoster();
    error InvalidWeights();

    constructor() {}

    struct Result {
        uint32 day;
        bytes32 root;
        bytes32 pairs;
        uint64 w;
        uint64 x;
        uint64 f;
    }

    function _prior(IBoundArchive book, FinalizedState memory e)
        private
        view
        returns (uint32 day, uint64 slot, bytes32 root)
    {
        day = uint32(e.nativeTimeMs / 86400000) + 1;
        if (
            day <= 20746 || day > 20764 || e.nativeTimeMs != 1792454400000 + uint256(e.slot) * 300000
                || e.verifierVersion != 24 || e.slot % 8 != 0
        ) revert MissingAuthority();
        slot = uint64(day - 20746) * 288;
        // For this calendar, the only exact old checkpoint with both T and
        // seven subsequent supporting frames before midnight is the fix.
        if (
            e.slot + 24 != slot || book.authorized(day - 1) != e.rosterRoot
                || book.observation(e.blockRoot)
                    != keccak256(abi.encode(Observation(e, e.slot + 16, e.slot + 23, e.rosterRoot)))
        ) {
            revert MissingAuthority();
        }
        root = book.authorized(day);
        if (root == 0) revert MissingAuthority();
    }

    function _roster(Result memory r, uint8 flags, uint32 count, bytes calldata b) private pure {
        if (
            b.length != 101 || bytes4(b[:4]) != 0x0c170001 || bytes32(b[4:36]) != r.root || bytes32(b[36:68]) == 0
                || uint32(bytes4(b[68:72])) != count || uint32(bytes4(b[72:76])) == 0
                || uint32(bytes4(b[72:76])) > count || uint64(bytes8(b[76:84])) != r.w
                || uint64(bytes8(b[84:92])) != r.x || uint64(bytes8(b[92:100])) != r.f || uint8(b[100]) != flags
                || flags > 1
                || r.root
                    != keccak256(
                        abi.encode(keccak256("6529.ChainRosterRoot.v1"), r.day, count, bytes32(b[36:68]), r.w, r.x, r.f)
                    )
        ) revert InvalidRoster();
    }

    function _weights(Result memory r, bytes calldata rows, uint32 count, bytes32 digest) private pure {
        if (
            r.pairs == 0 || count == 0 || count > 32 || r.w == 0 || rows.length != uint256(count) * 9
                || keccak256(rows) != digest
        ) revert InvalidWeights();
        uint256 w;
        uint256 x;
        uint256 f;
        for (uint256 i; i < rows.length; i += 9) {
            uint64 n = uint64(bytes8(rows[i:]));
            uint8 kind = uint8(rows[i + 8]);
            w += n;
            if (kind == 2) x += n;
            else if (kind == 1) f += n;
            else if (kind != 0) revert InvalidWeights();
        }
        if (w != r.w || x != r.x || f != r.f) revert InvalidWeights();
    }

    /// 0c29 version 2 uses ordered compressed-key and account pairs.
    /// An older key-only commitment must never reach the reuse path.
    function verify(bytes calldata plan, bytes calldata roster, bytes calldata rows)
        external
        view
        returns (Result memory r)
    {
        if (block.chainid != 31337) revert MissingAuthority();
        IBoundArchive book = IBoundArchive(msg.sender);
        FinalizedState memory e = book.latest();
        uint64 slot;
        (r.day, slot, r.root) = _prior(book, e);
        (uint32 rule, bytes32 prefix) = book.effectiveRule(e.slot);
        bytes calldata v = StateProof.verify(e.blockRoot, abi.encodePacked(hex"0c29", r.day), plan);
        bytes calldata b = StateProof.verify(e.blockRoot, abi.encodePacked(hex"0c17", r.day), roster);
        if (
            v.length != 211 || bytes4(v[:4]) != 0x0c290002 || bytes32(v[4:36]) != e.rosterRoot
                || uint64(bytes8(v[36:44])) != slot || uint32(bytes4(v[44:48])) != r.day || bytes32(v[48:80]) != r.root
                || prefix == 0 || bytes32(v[80:112]) != prefix || rule != e.rule || prefix != e.scheduleRoot
                || uint32(bytes4(v[112:116])) != rule || uint16(bytes2(v[116:118])) != 1
                || bytes32(plan[322:354]) != r.root || uint64(bytes8(plan[354:362])) != slot
        ) revert InvalidPlan();
        uint32 count = uint32(bytes4(v[118:122]));
        r.w = uint64(bytes8(v[122:130]));
        r.x = uint64(bytes8(v[130:138]));
        r.f = uint64(bytes8(v[138:146]));
        r.pairs = bytes32(v[147:179]);
        _roster(r, uint8(v[146]), count, b);
        _weights(r, rows, count, bytes32(v[179:211]));
    }
}
