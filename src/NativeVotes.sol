// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {SLH} from "./SLH.sol";

/// Wire format of the validator's adjacent-epoch experiment. Check the roster hash
/// against the previous authority before looking at any signatures.
library NativeVotes {
    uint256 internal constant ROW = 107;
    uint256 internal constant ENTRY = 7858;
    uint256 internal constant MAX_SEATS = 256;
    error BadRoster();
    error BadCertificate();
    error BadSignature(uint256 index);
    error InsufficientWeight(uint256 signed, uint256 total);

    struct Tally {
        bytes32 proposer;
        bytes32 key;
        uint64 total;
        uint64 signed;
    }

    function read(bytes calldata rows, uint256 offset) private pure returns (bytes32) {
        return bytes32(rows[offset:offset + 32]);
    }

    function weight(bytes calldata rows, uint256 offset) private pure returns (uint64) {
        return uint64(bytes8(rows[offset + 64:offset + 72]));
    }

    function checkRoot(bytes calldata rows, bytes32 root) internal pure returns (uint256 n) {
        n = rows.length / ROW;
        if (n == 0 || n > MAX_SEATS || n * ROW != rows.length) revert BadRoster();
        if (sha256(abi.encodePacked("6529.PQRoster.v1", hex"0001", uint16(n), rows)) != root) revert BadRoster();
    }

    /// Strictly increasing wire indices. A front-runner who submits one valid
    /// signature cannot block a later batch that overlaps the first one.
    function batch(bytes32 digest, bytes calldata rows, bytes calldata entries) internal view returns (uint256 mask) {
        if (entries.length == 0 || entries.length % ENTRY != 0 || entries.length / ENTRY > rows.length / ROW) {
            revert BadCertificate();
        }
        uint256 floor;
        for (uint256 offset; offset < entries.length; offset += ENTRY) {
            uint256 index = uint16(bytes2(entries[offset:offset + 2]));
            if (index < floor || index >= rows.length / ROW) revert BadCertificate();
            floor = index + 1;
            uint256 off = index * ROW;
            if (rows[off + 74] != 0x01 || !SLH.verify(read(rows, off + 75), digest, entries[offset + 2:offset + ENTRY]))
            {
                revert BadSignature(index);
            }
            mask |= uint256(1) << index;
        }
    }

    /// Sum every seat even if its key is inactive, new or unbound. The source
    /// roster rule requires unique public keys and consistent flags per account.
    function tally(bytes calldata rows, uint256 mask, bytes32 draw) internal pure returns (Tally memory t) {
        bytes32 last;
        for (uint256 off; off < rows.length; off += ROW) {
            bytes32 id = read(rows, off);
            uint64 w = weight(rows, off);
            uint16 flags = uint16(bytes2(rows[off + 72:off + 74]));
            bytes32 key = read(rows, off + 75);
            if (
                (off > 0 && id <= last) || w == 0 || (flags != 0 && flags != 1 && flags != 256)
                    || uint8(rows[off + 74]) > 1 || (key == 0) != (rows[off + 74] == 0)
            ) revert BadRoster();
            for (uint256 prev; prev < off; prev += ROW) {
                if (key != 0 && key == read(rows, prev + 75)) revert BadRoster();
                if (read(rows, off + 32) == read(rows, prev + 32) && flags != uint16(bytes2(rows[prev + 72:prev + 74])))
                {
                    revert BadRoster();
                }
            }
            last = id;
            t.total += w;
            if ((mask & (uint256(1) << (off / ROW))) != 0) {
                if (key == 0) revert BadRoster();
                t.signed += w;
            }
        }
        if (uint256(t.signed) * 3 <= uint256(t.total) * 2) revert InsufficientWeight(t.signed, t.total);
        uint256 point = uint256(draw) % t.total;
        for (uint256 off; off < rows.length; off += ROW) {
            uint64 w = weight(rows, off);
            if (point < w) {
                t.proposer = read(rows, off);
                t.key = read(rows, off + 75);
                if (t.key == 0) revert BadRoster();
                return t;
            }
            point -= w;
        }
        revert BadRoster();
    }
}
