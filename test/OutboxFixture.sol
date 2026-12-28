// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox} from "../src/r19/Outbox.sol";

interface OutboxJson {
    function readFile(string calldata path) external view returns (string memory);
    function parseJsonType(string calldata json, string calldata path, string calldata schema)
        external
        pure
        returns (bytes memory);
    function parseJsonUint(string calldata json, string calldata path) external pure returns (uint256);
    function parseJsonAddress(string calldata json, string calldata path) external pure returns (address);
    function parseJsonBytes32(string calldata json, string calldata path) external pure returns (bytes32);
    function parseJsonBytes32Array(string calldata json, string calldata path) external pure returns (bytes32[] memory);
    function parseJsonBytes(string calldata json, string calldata path) external pure returns (bytes memory);
}

/// Read the validator's vectors by field name. The generated proofs carry
/// outbox roots only. A synthetic block identifier keeps test pins separate.
library OutboxFixture {
    OutboxJson private constant vm = OutboxJson(address(uint160(uint256(keccak256("hevm cheat code")))));
    string private constant FILE = "fixtures/r19/outbox/vectors.json";
    string private constant ENTRY =
        "OutboxVector(uint64 index,uint8 issuerKind,bytes32 issuer,bytes32 policyHash,address line,uint64 seq,uint16 kind,bytes32 dataHash,uint64 notBefore,uint32 noticeSec,uint64 expiresAt,bytes32 origin,address register)";

    function readEntry(string memory json, string memory path) internal pure returns (Outbox.Entry memory) {
        return abi.decode(vm.parseJsonType(json, path, ENTRY), (Outbox.Entry));
    }

    function load(string memory path)
        internal
        view
        returns (Outbox.Entry memory e, Outbox.Proof memory p, bytes32 root, bytes memory payload, bytes32 id)
    {
        string memory json = vm.readFile(FILE);
        e = readEntry(json, path);
        uint256 count = vm.parseJsonUint(json, string.concat(path, ".count"));
        require(count <= type(uint32).max, "fixture count");
        p.count = uint64(count);
        p.siblings = vm.parseJsonBytes32Array(json, string.concat(path, ".siblings"));
        root = vm.parseJsonBytes32(json, string.concat(path, ".root"));
        p.blockRoot = keccak256(abi.encode("outbox fixture", root));
        payload = vm.parseJsonBytes(json, string.concat(path, ".payload"));
        id = vm.parseJsonBytes32(json, string.concat(path, ".entryId"));
        bytes32 network = vm.parseJsonBytes32(json, ".networkId");
        require(vm.parseJsonUint(json, ".destinationChainId") == 31337, "fixture destination");
        require(Outbox.entryId(network, 31337, e) == id && keccak256(payload) == e.dataHash, "fixture entry");
    }

    function eventBlock(string memory key) internal view returns (uint256) {
        return vm.parseJsonUint(vm.readFile(FILE), string.concat(".events.", key, ".blockNumber"));
    }

    /// Compare these complete logs to the validator's untruncated EthEvent
    /// encoding and leaf. This fixture places each at log index zero.
    function checkCarried(string memory key, uint16 line, address emitter, bytes32[] memory topics, bytes memory data)
        internal
        view
    {
        checkCarriedIn(vm.readFile(FILE), string.concat(".events.", key), line, emitter, topics, data);
    }

    function checkCarriedIn(
        string memory json,
        string memory path,
        uint16 line,
        address emitter,
        bytes32[] memory topics,
        bytes memory data
    ) internal pure {
        checkCarriedIn(json, path, line, emitter, topics, data, 0);
    }

    function checkCarriedIn(
        string memory json,
        string memory path,
        uint16 line,
        address emitter,
        bytes32[] memory topics,
        bytes memory data,
        uint32 logIndex
    ) internal pure {
        checkLogIn(json, path, emitter, topics, data);
        uint256 number = vm.parseJsonUint(json, string.concat(path, ".blockNumber"));
        require(number <= type(uint64).max, "event block");
        uint64 height = uint64(number);
        require(line == vm.parseJsonUint(json, string.concat(path, ".line")), "event line");
        require(vm.parseJsonUint(json, string.concat(path, ".logIndex")) == logIndex, "event index");
        uint32 length = uint32(data.length);
        bytes memory list = abi.encodePacked(uint32(topics.length), topics);
        bytes memory encoded = abi.encodePacked(line, height, logIndex, list, length, length, data);
        require(
            keccak256(encoded) == keccak256(vm.parseJsonBytes(json, string.concat(path, ".encoded"))), "event bytes"
        );
        bytes32 leaf = keccak256(
            abi.encode(
                keccak256("6529.EthEvent.v1"), line, emitter, height, logIndex, keccak256(list), length, keccak256(data)
            )
        );
        require(leaf == vm.parseJsonBytes32(json, string.concat(path, ".leaf")), "event leaf");
    }

    function checkLog(string memory key, address emitter, bytes32[] memory topics, bytes memory data) internal view {
        checkLogIn(vm.readFile(FILE), string.concat(".events.", key), emitter, topics, data);
    }

    function checkLogIn(
        string memory json,
        string memory path,
        address emitter,
        bytes32[] memory topics,
        bytes memory data
    ) private pure {
        require(emitter == vm.parseJsonAddress(json, string.concat(path, ".address")), "event address");
        bytes32[] memory expected = vm.parseJsonBytes32Array(json, string.concat(path, ".topics"));
        require(keccak256(abi.encode(topics)) == keccak256(abi.encode(expected)), "event topics");
        require(keccak256(data) == keccak256(vm.parseJsonBytes(json, string.concat(path, ".data"))), "event data");
    }
}
