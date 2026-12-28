// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Message, Proof, IBridge} from "./BridgeTypes.sol";

/// One authority per target and selector, isolated from every asset vault.
/// Anyone may fund this adapter. Only the proved action can spend its balance.
contract DecisionExecutor {
    IBridge public immutable bridge;
    bytes32 public immutable bridgeHash;
    address public immutable target;
    bytes32 public immutable targetHash;
    bytes4 public immutable selector;
    bool private running;

    event Executed(uint64 indexed nonce, bytes32 indexed payloadHash);

    constructor(IBridge b, address destination, bytes4 method) {
        require(block.chainid == 31337 && address(b).code.length > 0 && destination.code.length > 0);
        require(destination != address(b) && destination != address(this) && method != 0);
        bridge = b;
        bridgeHash = address(b).codehash;
        target = destination;
        targetHash = destination.codehash;
        selector = method;
    }

    receive() external payable {
        require(block.chainid == 31337);
    }

    function execute(Message calldata m, Proof calldata p, bytes calldata payload) external {
        require(block.chainid == 31337 && !running && address(bridge).codehash == bridgeHash, "unavailable");
        require(m.adapter == address(this) && payload.length <= 8416 && m.payloadHash == keccak256(payload), "payload");
        (address to, bytes32 code, uint256 value, uint64 limit, bytes memory data, bytes32 expected) =
            abi.decode(payload, (address, bytes32, uint256, uint64, bytes, bytes32));
        require(keccak256(abi.encode(to, code, value, limit, data, expected)) == m.payloadHash, "encoding");
        require(to == target && code == targetHash && to.codehash == code, "target");
        require(data.length >= 4 && data.length <= 8192 && bytes4(data) == selector, "selector");
        require(limit >= 5000 && limit <= 5_000_000 && expected != 0, "bounds");
        running = true;
        bridge.consume(m, p);

        // gasLimit includes the EVM's value stipend. Leave room for EIP-150,
        // a warm CALL and cleanup. Copy at most 4 KiB of return data.
        require(gasleft() >= uint256(limit) * 64 / 63 + 50_000, "gas");
        uint256 forwarded = value == 0 ? uint256(limit) : limit - 2300;
        bytes32 actual;
        assembly ("memory-safe") {
            if iszero(call(forwarded, to, value, add(data, 32), mload(data), 0, 0)) { revert(0, 0) }
            let size := returndatasize()
            if gt(size, 4096) { revert(0, 0) }
            let tmp := mload(0x40)
            returndatacopy(tmp, 0, size)
            actual := keccak256(tmp, size)
        }
        require(actual == expected, "result");
        running = false;
        emit Executed(m.nonce, m.payloadHash);
    }
}
