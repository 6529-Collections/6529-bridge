// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "./ICheckpoints.sol";
import {IOutboxAdmissions} from "./ConsumptionRegister.sol";
import {StateProof} from "./StateProof.sol";

/// The local profile supports one contract at index zero per fungible line.
/// Callers authenticate blockRoot against the checkpoint source first.
library BridgeRecords {
    error InvalidRecord();

    struct Line {
        uint8 kind;
        uint8 status;
        address remoteToken;
        address account;
        uint64 seen;
        uint16 registerLine;
        uint128 cap;
        uint128 minAmount;
        uint128 out;
        uint128 refunded;
    }

    function record(bytes32 blockRoot, bytes memory key, bytes calldata proof, uint256 length)
        internal
        pure
        returns (bytes calldata v)
    {
        v = StateProof.verify(blockRoot, key, proof);
        if (v.length != length || bytes2(v[2:4]) != 0x0001 || uint32(bytes4(proof[70:74])) != 19) {
            revert InvalidRecord();
        }
    }

    function readLine(bytes32 blockRoot, bytes32 lineId, bytes calldata proof) internal pure returns (Line memory l) {
        bytes calldata v = record(blockRoot, abi.encodePacked(hex"1601", lineId), proof, 405);
        // BridgeLineValue: contracts and seen each have one element. Reject
        // successor records rather than interpreting an index as a list offset.
        if (
            bytes4(v[70:74]) != 0x00000001 || bytes4(v[106:110]) != 0x00000001 || bytes12(v[38:50]) != 0
                || bytes12(v[74:86]) != 0 || bytes32(v[340:372]) != bytes32(v[74:106])
        ) revert InvalidRecord();
        l.kind = uint8(v[4]);
        l.status = uint8(v[5]);
        l.remoteToken = address(bytes20(v[50:70]));
        l.account = address(bytes20(v[86:106]));
        l.seen = uint64(bytes8(v[110:118]));
        l.registerLine = uint16(bytes2(v[118:120]));
        l.cap = uint128(bytes16(v[125:141]));
        l.minAmount = uint128(bytes16(v[153:169]));
        l.out = uint128(bytes16(v[193:209]));
        l.refunded = uint128(bytes16(v[209:225]));
    }
}

/// Permissionless W8 admission from one accepted block. The synthetic
/// EthLine listings stand in for independent deployed-code verification.
contract BridgeAdmissions is IOutboxAdmissions {
    struct Proof {
        bytes32 blockRoot;
        uint16 lineNumber;
        bytes contractProof;
        bytes lineProof;
        bytes ethLineProof;
        bytes registerProof;
    }

    ICheckpoints public immutable checkpoints;
    bytes32 public immutable network;
    mapping(address => bytes32) private binding;

    error InvalidAdmission();
    event Admitted(address indexed line, bytes32 indexed lineId, address register, bytes32 blockRoot);

    constructor(ICheckpoints source, bytes32 networkId) {
        if (block.chainid != 31337 || address(source).code.length == 0 || networkId == 0) revert InvalidAdmission();
        checkpoints = source;
        network = networkId;
    }

    function admitted(address register, address line, bytes32 issuer, uint16 kind) external view returns (bool) {
        return binding[line] == keccak256(abi.encode(register, issuer, kind));
    }

    function admit(address register, bytes32 lineId, Proof calldata p) external returns (BridgeRecords.Line memory l) {
        (bytes32 sourceNetwork,,,,) = checkpoints.checkpoint(p.blockRoot);
        if (
            block.chainid != 31337 || sourceNetwork != network || binding[msg.sender] != 0 || lineId == 0
                || register.code.length == 0 || msg.sender.code.length == 0
        ) revert InvalidAdmission();

        l = BridgeRecords.readLine(p.blockRoot, lineId, p.lineProof);
        if (
            bytes32(p.lineProof[38:70]) != network || l.status != 1 || (l.kind != 1 && l.kind != 2)
                || l.account != msg.sender || l.registerLine == 0
        ) {
            revert InvalidAdmission();
        }
        bytes calldata c = BridgeRecords.record(
            p.blockRoot, abi.encodePacked(hex"1603", bytes32(uint256(uint160(msg.sender)))), p.contractProof, 50
        );
        if (bytes32(c[4:36]) != lineId || c[36] != 0 || uint16(bytes2(c[37:39])) != l.registerLine || c[41] != 0) {
            revert InvalidAdmission();
        }
        _listed(p.blockRoot, p.lineNumber, msg.sender, l.kind == 1 ? 5 : 4, p.ethLineProof);
        _listed(p.blockRoot, l.registerLine, register, 6, p.registerProof);
        binding[msg.sender] = keccak256(abi.encode(register, lineId, uint16(l.kind + 2)));
        emit Admitted(msg.sender, lineId, register, p.blockRoot);
    }

    function _listed(bytes32 root, uint16 number, address account, uint8 role, bytes calldata proof) private view {
        bytes calldata v = BridgeRecords.record(root, abi.encodePacked(hex"0e06", number), proof, 117);
        if (
            number == 0 || address(bytes20(v[4:24])) != account || uint8(v[56]) != role || v[59] != 0x02
                || block.number < uint64(bytes8(v[76:84])) || v[116] != 0
        ) revert InvalidAdmission();
    }
}
