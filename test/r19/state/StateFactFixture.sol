// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState, IStateBridge} from "./IStateBridge.sol";

/// Test double for measuring reads alone. The constructor supplies an unauthenticated fixture.
contract FixedFactBridge is IStateBridge {
    bytes32 public immutable bootstrap;
    FinalizedState private fixture;

    constructor(FinalizedState memory state, bytes32 pin) {
        require(block.chainid == 31337);
        fixture = state;
        bootstrap = pin;
    }

    function latest() external view returns (FinalizedState memory) {
        return fixture;
    }

    function advance(bytes calldata) external pure returns (FinalizedState memory) {
        revert("fixture only");
    }
}

/// Test inputs for profilers without Solidity library linkage.
contract StateFactSamples {
    function sample()
        external
        pure
        returns (FinalizedState memory state, bytes[] memory keys, bytes[] memory records, bytes[] memory proofs)
    {
        (keys, records) = StateFactFixture.inputs();
        (state, proofs) = StateFactFixture.build(keys, records, 19);
    }
}

/// Test-only StateProof v1 encoder. Uses synthetic records with native encodings.
/// No chain produced this block. A successful read tests the consumer only.
library StateFactFixture {
    address internal constant WALLET = 0x1111111111111111111111111111111111111111;
    bytes32 internal constant NETWORK = keccak256("test network");
    bytes32 internal constant PERSON = keccak256("test principal");
    bytes32 internal constant CATEGORY = keccak256(abi.encode(keccak256("6529.RepCategory.v1"), keccak256("art")));
    bytes32 internal constant DECISION = keccak256("test decision");
    bytes32 internal constant PROPOSAL = keccak256("test proposal");
    bytes32 internal constant WORK = keccak256("test work");
    bytes32 internal constant ASSET = keccak256("test asset");
    uint64 internal constant AT = 1_799_999_999_000;
    int128 internal constant SCORE = 37;

    struct Leaf {
        bytes32 hash;
        uint256 path;
        uint16 depth;
        uint256 bitmap;
        uint32 count;
        bytes siblings;
    }

    function sample() internal pure returns (FinalizedState memory, bytes[] memory) {
        (bytes[] memory keys, bytes[] memory records) = inputs();
        return build(keys, records, 19);
    }

    function inputs() internal pure returns (bytes[] memory keys, bytes[] memory records) {
        keys = new bytes[](8);
        records = new bytes[](8);
        keys[0] = abi.encodePacked(hex"0102", WALLET);
        records[0] = abi.encodePacked(hex"01020001", PERSON, uint8(7), bytes32(0), uint32(0), uint8(0));
        keys[1] = abi.encodePacked(hex"0101", PERSON);
        records[1] = bytes.concat(
            abi.encodePacked(hex"010100010101", uint64(2), WALLET, uint32(8), "testvote"),
            abi.encodePacked(uint64(0), uint16(0), uint16(0), uint8(1), uint32(0), uint8(0), uint32(0))
        );
        keys[2] = abi.encodePacked(hex"070401", PERSON, uint8(1), CATEGORY);
        records[2] = abi.encodePacked(hex"07040001", SCORE, uint64(2));
        keys[3] = hex"0f06";
        records[3] = abi.encodePacked(hex"0f060001", DECISION);
        keys[4] = abi.encodePacked(hex"010b", PROPOSAL);
        records[4] = _executed();
        keys[5] = abi.encodePacked(hex"060a", DECISION, AT);
        records[5] = bytes.concat(
            abi.encodePacked(hex"060a0001", uint32(1), uint8(2), uint32(0), uint32(1)),
            abi.encodePacked(keccak256("entry"), uint8(1), int128(-4), AT - 1, uint64(30), uint32(1)),
            abi.encodePacked(keccak256("template"), uint64(32), uint8(3), uint32(1), uint8(1))
        );
        keys[6] = abi.encodePacked(hex"090101", PERSON, ASSET);
        records[6] = abi.encodePacked(hex"09010001", uint128(109));
        keys[7] = abi.encodePacked(hex"1711", WORK, uint8(1), uint64(5));
        records[7] = abi.encodePacked(hex"17110001", bytes12(0), WALLET, uint8(1), uint16(0), new bytes(298));
    }

    function _executed() private pure returns (bytes memory) {
        bytes32 account = keccak256(abi.encode(keccak256("6529.SystemAccount.v1"), keccak256("NETWORK")));
        bytes32 action = keccak256(
            abi.encode(bytes32(0x6eb937ba7530a7379810528466b91bdf5d3ba2c1e1baeb30fa69342b2f346d90), DECISION)
        );
        return bytes.concat(
            abi.encodePacked(
                hex"010b0002",
                account,
                bytes32(uint256(10)),
                uint32(19),
                uint16(0x0d08),
                uint16(1),
                action,
                uint32(32),
                DECISION
            ),
            abi.encodePacked(
                uint8(0),
                bytes32(uint256(0x1234)),
                uint32(20480),
                bytes32(uint256(0xbeef)),
                uint64(1000),
                uint32(8),
                uint64(1),
                type(uint64).max,
                uint64(0)
            ),
            abi.encodePacked(uint8(2), uint16(0), uint32(1), uint128(800), uint32(5), uint32(5), uint64(850), uint32(0))
        );
    }

    /// A small application tree with only present keys. One set bit per input.
    function build(bytes[] memory keys, bytes[] memory records, uint32 rule)
        internal
        pure
        returns (FinalizedState memory state, bytes[] memory proofs)
    {
        require(keys.length != 0 && keys.length <= 16 && keys.length == records.length);
        Leaf[] memory leaves = new Leaf[](keys.length);
        for (uint256 i; i < keys.length; ++i) {
            bytes32 path = keccak256(abi.encodePacked(keccak256("6529.StatePath.v1"), keys[i]));
            leaves[i].path = uint256(path);
            leaves[i].hash = keccak256(abi.encode(keccak256("6529.StateLeaf.v1"), path, keccak256(records[i])));
        }
        bytes32 top = _tree(leaves, (uint256(1) << keys.length) - 1, 0);
        bytes memory prefix;
        (state, prefix) = _header(rule, uint64(keys.length), top);
        proofs = new bytes[](keys.length);
        for (uint256 i; i < keys.length; ++i) {
            Leaf memory leaf = leaves[i];
            // These arrays are local fixtures with short keys and values.
            require(keys[i].length <= 128 && records[i].length <= 4096);
            proofs[i] = bytes.concat(
                prefix,
                abi.encodePacked(uint32(keys[i].length), keys[i], uint8(1), uint32(records[i].length), records[i]),
                abi.encodePacked(leaf.depth, hex"0100", leaf.bitmap, leaf.count, leaf.siblings)
            );
        }
    }

    function _tree(Leaf[] memory leaves, uint256 set, uint16 depth) private pure returns (bytes32) {
        if (set == 0) return 0;
        uint256 right;
        require(depth < 256);
        uint256 bit = uint256(1) << (255 - depth);
        for (uint256 i; i < leaves.length; ++i) {
            uint256 flag = uint256(1) << i;
            if (set & flag == 0) continue;
            if (set == flag) {
                leaves[i].depth = depth;
                return leaves[i].hash;
            }
            if (leaves[i].path & bit != 0) right |= flag;
        }
        bytes32 a = _tree(leaves, set ^ right, depth + 1);
        bytes32 b = _tree(leaves, right, depth + 1);
        for (uint256 i; i < leaves.length; ++i) {
            uint256 flag = uint256(1) << i;
            if (set & flag == 0) continue;
            bytes32 sibling = right & flag != 0 ? a : b;
            if (sibling != 0) {
                leaves[i].bitmap |= bit;
                leaves[i].siblings = bytes.concat(leaves[i].siblings, sibling);
                ++leaves[i].count;
            }
        }
        return keccak256(abi.encode(keccak256("6529.StateNode.v1"), a, b));
    }

    function _header(uint32 rule, uint64 n, bytes32 top)
        private
        pure
        returns (FinalizedState memory s, bytes memory prefix)
    {
        s.network = NETWORK;
        s.epoch = 8;
        s.slot = 64;
        s.height = 64;
        s.nativeTimeMs = 1_800_000_000_000;
        s.rule = rule;
        s.scheduleRoot = keccak256("test schedule");
        s.rosterRoot = keccak256("test roster");
        s.continuation = keccak256("test continuation");
        s.verifierVersion = 1;
        bytes32[18] memory words;
        words[0] = keccak256("6529.State.v2");
        words[1] = s.network;
        words[2] = bytes32(uint256(rule));
        words[3] = bytes32(uint256(s.height));
        words[4] = bytes32(uint256(s.nativeTimeMs));
        words[5] = bytes32(uint256(s.epoch));
        words[6] = keccak256(abi.encode(keccak256("6529.AppStateRoot.v1"), n, top));
        words[12] = s.rosterRoot;
        words[17] = s.scheduleRoot;
        s.stateRoot = keccak256(abi.encode(words));
        bytes32 fieldsHash = keccak256("test header");
        s.blockRoot = keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), s.stateRoot, fieldsHash));
        prefix = bytes.concat(
            abi.encodePacked(hex"411400010001", fieldsHash, s.network, s.rule, s.height, s.nativeTimeMs, s.epoch),
            abi.encodePacked(words[6], new bytes(160), s.rosterRoot, new bytes(104), s.scheduleRoot),
            abi.encodePacked(uint8(1), n, top)
        );
    }
}
