// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// @notice Recompute a validator BlockBody v1 commitment on the eight-slot trial.
/// @dev The caller authenticates the header, compares body.length with bodyBytes
/// and checks every returned vote against its committee, signature and ancestry.
/// SYSTEM, AUTH and FAULTS are committed as raw CE items. Their execution,
/// transaction admissibility and results belong to the validator.
contract NativeBody {
    struct Context {
        uint64 slot;
        uint64 nativeTime;
        uint32 day;
        uint32 version;
        bytes32 parent;
        bytes32 proposer;
        bytes32 mix;
        bytes32 network;
    }

    struct Tx {
        bytes32 id;
        bytes signatures;
    }

    error InvalidBody();
    error WrongContext();
    error WrongCommitment();
    error UnsupportedItem();
    error InvalidTransaction();

    function check(bytes calldata body, Context calldata ctx, bytes32 expected, Tx[] calldata txs)
        external
        pure
        returns (bytes[] memory votes)
    {
        if (body.length < 8 || bytes4(body) != 0x41020001 || ctx.version == 0 || ctx.version > 18) {
            revert InvalidBody();
        }
        uint256 sections = uint32(bytes4(body[4:]));
        if (sections == 0 || sections > 6) revert InvalidBody();
        bytes32[] memory roots = new bytes32[](sections);
        uint256 pos = 8;
        uint16 previous;
        votes = new bytes[](0);
        for (uint256 s; s < sections; ++s) {
            if (pos + 6 > body.length) revert InvalidBody();
            uint16 id = uint16(bytes2(body[pos:]));
            uint256 count = uint32(bytes4(body[pos + 2:]));
            pos += 6;
            // Check bounds before allocation. Every item has at least a length prefix.
            if (id <= previous || id > 6 || count == 0 || count > (body.length - pos) / 4) revert InvalidBody();
            if (s == 0 && (id != 1 || count != 1)) revert WrongContext();
            if (id == 3) votes = new bytes[](count);
            if (id == 6 && count != txs.length) revert InvalidTransaction();

            bytes32[] memory leaves = new bytes32[](count);
            for (uint256 i; i < count; ++i) {
                if (pos + 4 > body.length) revert InvalidBody();
                uint256 size = uint32(bytes4(body[pos:]));
                pos += 4;
                if (size == 0 || pos + size > body.length) revert InvalidBody();
                bytes calldata item = body[pos:pos + size];
                pos += size;
                if (id == 6) {
                    leaves[i] = _rating(item, ctx.version, ctx.network, txs[i]);
                    continue;
                }
                if (id == 1) {
                    _context(item, ctx);
                } else if (id == 3) {
                    if (size < 254) revert InvalidBody();
                    uint256 n = uint32(bytes4(item[154:]));
                    if (n == 0 || n > 4096 || size != 254 + 2 * n) revert InvalidBody();
                    votes[i] = item;
                } else {
                    _known(id, item, ctx.version);
                }
                leaves[i] = keccak256(abi.encode(keccak256("6529.BodyItem.v1"), id, keccak256(item)));
            }
            roots[s] = keccak256(
                abi.encode(keccak256("6529.BodySectionLeaf.v1"), id, _root(keccak256("6529.BodySection.v1"), leaves))
            );
            previous = id;
        }
        if (pos != body.length) revert InvalidBody();
        if (previous != 6 && txs.length != 0) revert InvalidTransaction();
        if (_root(keccak256("6529.BodyRoot.v1"), roots) != expected) revert WrongCommitment();
    }

    function _context(bytes calldata item, Context calldata ctx) private pure {
        if (
            item.length != 128
                || keccak256(item)
                    != keccak256(
                        abi.encodePacked(
                            ctx.slot,
                            ctx.nativeTime,
                            uint64(ctx.slot / 8),
                            ctx.day,
                            ctx.version,
                            ctx.parent,
                            ctx.proposer,
                            ctx.mix
                        )
                    )
        ) revert WrongContext();
    }

    function _known(uint16 id, bytes calldata item, uint32 version) private pure {
        if (item.length <= 2) revert UnsupportedItem();
        uint16 kind = uint16(bytes2(item));
        if (id == 2) {
            // TDH apply, TDH attestation, Ethereum head and Ethereum events.
            if (
                kind == 1 || (kind == 2 && version >= 5) || (kind == 4 && version >= 13) || (kind == 5 && version >= 18)
            ) return;
        } else if (id == 4) {
            if (kind == 1 || kind == 2 || kind == 3 || kind == 5 || kind == 6) return;
        } else if (id == 5 && kind >= 1 && kind <= 4) {
            return;
        }
        revert UnsupportedItem();
    }

    function _root(bytes32 tag, bytes32[] memory level) private pure returns (bytes32) {
        for (uint256 width = level.length; width > 1; width = (width + 1) / 2) {
            for (uint256 i; i < width; i += 2) {
                level[i / 2] = i + 1 == width
                    ? level[i]
                    : keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), level[i], level[i + 1]));
            }
        }
        return keccak256(abi.encode(tag, level.length, level[0]));
    }

    string private constant HEADER = "TxHeader(uint32 ruleVersion,bytes32 principal,uint8 keyType,bytes32 keyId,bytes32 authRef,"
        "uint32 nonceLane,uint64 nonce,uint64 notBefore,uint64 expiresAt,uint64 ethRefNumber,"
        "bytes32 ethRefHash,uint8 feeMode,bytes32 sponsorRef,uint128 maxFee,uint64 maxWork,uint128 tipPerRU)";
    string private constant RATING =
        "RatingSetBody(uint8 matter,uint8 targetKind,bytes32 target,bytes32 category,string categoryName,int64 value,uint64 priorVersion)";

    /// Principal ratings in the trial use one ordinary wallet. Absent references
    /// occupy one zero byte each in CE and zero words in the typed header.
    /// The validator decides category existence and enforces the rating budget.
    function _rating(bytes calldata raw, uint32 version, bytes32 network, Tx calldata tx_)
        private
        pure
        returns (bytes32)
    {
        if (
            version < 6 || raw.length < 346 || bytes4(raw) != 0x40010001 || bytes32(raw[4:]) != network
                || uint32(bytes4(raw[36:])) != version || raw[72] != 0x01 || raw[105] != 0 || raw[134] != 0
                || raw[136] != 0 || bytes4(raw[177:]) != 0x07010001 || raw[182] != 0x01
        ) revert UnsupportedItem();

        uint256 nameLength = uint32(bytes4(raw[247:]));
        if (raw.length != 346 + nameLength) revert UnsupportedItem();
        bytes32 target = bytes32(raw[183:]);
        if (target == 0 || target == bytes32(raw[40:])) revert UnsupportedItem();
        uint8 matter = uint8(raw[181]);
        bytes32 category = bytes32(raw[215:]);
        if (matter == 2) {
            if (category != 0 || nameLength != 0) revert UnsupportedItem();
        } else if (matter == 1) {
            // REP category IDs use the lowercase key. The signed body retains
            // the exact spelling, or an empty name for an existing category.
            if (category != keccak256(abi.encode(keccak256("6529.RepCategory.v1"), keccak256("art")))) {
                revert UnsupportedItem();
            }
            if (nameLength != 0 && (nameLength != 3 || (bytes3(raw[251:]) | 0x202020) != bytes3("art"))) {
                revert UnsupportedItem();
            }
        } else {
            revert UnsupportedItem();
        }

        // Exactly one ordinary wallet signature, no co-signatures or proof.
        bytes calldata signatures = raw[267 + nameLength:];
        if (
            bytes10(signatures) != 0x00000001000100000041 || bytes4(signatures[75:]) != 0
                || keccak256(signatures) != keccak256(tx_.signatures)
        ) revert InvalidTransaction();

        bytes32 header = keccak256(
            abi.encode(
                keccak256(bytes(HEADER)),
                version,
                bytes32(raw[40:]),
                uint8(1),
                bytes32(raw[73:]),
                bytes32(0),
                uint32(bytes4(raw[106:])),
                uint64(bytes8(raw[110:])),
                uint64(bytes8(raw[118:])),
                uint64(bytes8(raw[126:])),
                uint64(0),
                bytes32(0),
                uint8(raw[135]),
                bytes32(0),
                uint128(bytes16(raw[137:])),
                uint64(bytes8(raw[153:])),
                uint128(bytes16(raw[161:]))
            )
        );
        bytes32 rating = keccak256(
            abi.encode(
                keccak256(bytes(RATING)),
                matter,
                uint8(1),
                target,
                category,
                keccak256(raw[251:251 + nameLength]),
                int64(uint64(bytes8(raw[251 + nameLength:]))),
                uint64(bytes8(raw[259 + nameLength:]))
            )
        );
        bytes32 domain = keccak256(
            abi.encode(
                keccak256("EIP712Domain(string name,string version,bytes32 salt)"),
                keccak256("6529 Network"),
                keccak256("1"),
                network
            )
        );
        bytes32 primary = keccak256(abi.encodePacked("RatingSet(TxHeader header,RatingSetBody body)", RATING, HEADER));
        bytes32 message = keccak256(abi.encode(primary, header, rating));
        bytes32 id = keccak256(abi.encodePacked(hex"1901", domain, message));
        if (id != tx_.id) revert InvalidTransaction();
        return keccak256(abi.encode(keccak256("6529.TxLeaf.v1"), id, keccak256(signatures)));
    }
}
