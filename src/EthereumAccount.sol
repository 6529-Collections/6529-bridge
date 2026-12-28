// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeInbox, ActionProof} from "./NativeInbox.sol";

/// A decision may spend this account's assets. Keep it separate from bridge escrow.
/// Every caller, including the deployer, must supply the same authorization.
contract EthereumAccount {
    NativeInbox public immutable inbox;
    bytes32 public immutable inboxCode;
    uint64 public settled;
    mapping(bytes32 => bool) public used;
    bool private running;

    event Executed(uint64 indexed nonce, bytes32 indexed decision, bytes32 indexed leaf, address target, uint256 value);
    event ExpiredByTime(
        bytes32 indexed domain, uint64 indexed nonce, bytes32 indexed leaf, address adapter, uint64 deadline
    );
    event Funded(address indexed payer, uint256 value);
    error InvalidInbox();
    error InvalidOrder();
    error InvalidTime();
    error InvalidInstruction();
    error ChangedTarget();
    error InsufficientGas();
    error ExecutionFailed();

    constructor(NativeInbox source) {
        if (address(source).code.length == 0 || source.destination() != block.chainid) revert InvalidInbox();
        inbox = source;
        inboxCode = address(source).codehash;
    }

    receive() external payable {
        if (inbox.adapter() != address(this) || inbox.destination() != block.chainid) revert InvalidInbox();
        emit Funded(msg.sender, msg.value);
    }

    function settle(ActionProof calldata p, bytes32 payloadHash) private returns (bytes32) {
        if (running || p.nonce != settled + 1 || used[p.id]) revert InvalidOrder();
        if (address(inbox).codehash != inboxCode || inbox.adapter() != address(this)) revert InvalidInbox();
        bytes32 leaf = inbox.verify(p, payloadHash);
        settled = p.nonce;
        used[p.id] = true;
        return leaf;
    }

    /// This terminal event cannot also be produced by a successful execution.
    /// A source refund requires a finalized Ethereum receipt from this account.
    function expire(ActionProof calldata p, bytes32 payloadHash) external {
        if (block.timestamp <= p.deadline) revert InvalidTime();
        bytes32 leaf = settle(p, payloadHash);
        emit ExpiredByTime(inbox.domain(), p.nonce, leaf, address(this), p.deadline);
    }

    /// A zero code hash selects a plain ETH payment. Other instructions pin
    /// runtime code, calldata, exact value, gas budget and returned bytes.
    function execute(ActionProof calldata p, bytes calldata payload) external {
        if (block.timestamp > p.deadline) revert InvalidTime();
        if (payload.length > 4096) revert InvalidInstruction();
        bytes32 leaf = settle(p, keccak256(payload));
        (address to, bytes32 code, uint256 value, uint64 limit, bytes memory data, bytes32 expected) =
            abi.decode(payload, (address, bytes32, uint256, uint64, bytes, bytes32));
        if (
            keccak256(abi.encode(to, code, value, limit, data, expected)) != keccak256(payload) || to == address(this)
                || to == address(inbox) || uint160(to) <= 0xffff || limit < 5000 || limit > 5_000_000 || expected == 0
        ) revert InvalidInstruction();
        if (code == 0) {
            if (to.code.length != 0 || data.length != 0 || value == 0) revert ChangedTarget();
        } else if (to.code.length == 0 || to.codehash != code) {
            revert ChangedTarget();
        }
        running = true;
        // Reserve the EIP-150 margin, possible new-account charge and cleanup.
        if (gasleft() < uint256(limit) * 64 / 63 + 80_000) revert InsufficientGas();
        uint256 forward = value == 0 ? limit : limit - 2300;
        bool ok;
        bytes32 result;
        assembly ("memory-safe") {
            ok := call(forward, to, value, add(data, 32), mload(data), 0, 0)
            let size := returndatasize()
            if gt(size, 4096) { revert(0, 0) }
            let tmp := mload(0x40)
            returndatacopy(tmp, 0, size)
            result := keccak256(tmp, size)
        }
        if (!ok || result != expected) revert ExecutionFailed();
        running = false;
        emit Executed(p.nonce, p.id, leaf, to, value);
    }
}
