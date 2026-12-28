// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox} from "./Outbox.sol";
import {ConsumptionRegister} from "./ConsumptionRegister.sol";

/// Local NETWORK treasury. Its entire balance is separate from asset custody.
/// This profile supports a pinned no-return counter and plain test ETH only.
contract NetworkAccount {
    struct Call {
        address target;
        bytes32 codeHash;
        uint128 value;
        uint64 gasLimit;
        bytes data;
        uint64 prevExpiresAt;
    }

    struct Cancellation {
        uint64 index;
        uint64 seq;
        bytes32 entryId;
        uint64 prevExpiresAt;
    }

    struct Mark {
        bool cancelled;
        uint64 prevExpiresAt;
    }

    ConsumptionRegister public immutable register;
    bytes32 public immutable policy;
    address public immutable counter;
    bytes32 public immutable counterCode;
    bytes32 public constant NETWORK = keccak256(abi.encode(keccak256("6529.SystemAccount.v1"), keccak256("NETWORK")));
    uint64 public next;
    mapping(uint64 seq => Mark) public marks;

    event Funded(address indexed sender, uint256 amount);
    event Executed(bytes32 indexed proposal, bytes32 indexed entryId, uint64 seq, address target, uint128 value);
    event Cancelled(bytes32 indexed proposal, bytes32 indexed entryId, uint64 seq);

    error InvalidConfiguration();
    error InvalidAuthority();
    error InvalidCall();
    error InvalidOrder();
    error InsufficientGas();
    error CallFailed();

    constructor(ConsumptionRegister open, bytes32 policyHash, address testCounter) {
        if (
            block.chainid != 31337 || address(open.admissions()) != address(0) || policyHash == 0
                || testCounter.code.length == 0
        ) revert InvalidConfiguration();
        register = open;
        policy = policyHash;
        counter = testCounter;
        counterCode = testCounter.codehash;
    }

    receive() external payable {
        emit Funded(msg.sender, msg.value);
    }

    function checkIssuer(Outbox.Entry calldata e, uint16 kind) private view {
        if (
            e.kind != kind || e.issuerKind != 3 || e.issuer != NETWORK || e.policyHash != policy
                || e.origin == bytes32(0)
        ) revert InvalidAuthority();
    }

    /// The validator checks the target's issuer, line, register, id and expiry
    /// at dispatch. The VOID payload commits its sequence and previous expiry.
    function cancel(Outbox.Entry calldata e, Outbox.Proof calldata proof, Cancellation calldata c) external {
        checkIssuer(e, 2);
        if (e.seq != 0 || e.noticeSec != 0 || e.notBefore != 0 || e.index <= c.index) revert InvalidOrder();
        bytes32 payload = keccak256(abi.encode(keccak256("6529.OutboxVoid.v1"), c));
        register.consume(e, proof, payload, msg.sender);
        if (c.seq >= next && !marks[c.seq].cancelled) {
            marks[c.seq] = Mark(true, c.prevExpiresAt);
            emit Cancelled(e.origin, c.entryId, c.seq);
        }
    }

    // Deadlines never decrease. A later call may pass expired predecessors
    // and any contiguous run of voids, even when the void arrived first.
    function checkOrder(uint64 seq, uint64 previous) private view {
        if (seq < next || marks[seq].cancelled) revert InvalidOrder();
        if (block.timestamp >= previous) return;
        while (seq > next) {
            Mark memory mark = marks[--seq];
            if (!mark.cancelled) revert InvalidOrder();
            if (block.timestamp >= mark.prevExpiresAt) return;
        }
    }

    function execute(Outbox.Entry calldata e, Outbox.Proof calldata proof, Call calldata c) external {
        checkIssuer(e, 1);
        if (e.noticeSec < 7 days || c.prevExpiresAt > e.expiresAt) revert InvalidCall();
        checkOrder(e.seq, c.prevExpiresAt);
        address target = c.target;
        if (c.gasLimit == 0 || c.gasLimit > 16_000_000) revert InvalidCall();
        if (c.codeHash == 0) {
            if (
                c.value == 0 || c.data.length != 0 || target.code.length != 0 || uint160(target) <= 0xffff
                    || c.gasLimit < 2300
            ) revert InvalidCall();
        } else if (
            target != counter || target.codehash != counterCode || c.codeHash != counterCode || c.value != 0
                || c.data.length != 4 || bytes4(c.data) != bytes4(keccak256("increment()"))
        ) {
            revert InvalidCall();
        }
        bytes32 payload = keccak256(
            abi.encode(
                keccak256("6529.OutboxCall.v1"),
                address(this),
                target,
                c.codeHash,
                c.value,
                uint8(0),
                c.gasLimit,
                keccak256(c.data),
                c.prevExpiresAt
            )
        );
        bytes32 id = register.consume(e, proof, payload, msg.sender);
        next = e.seq + 1;
        // Include the value stipend in the committed gas budget. Reserve the
        // EIP-150 margin, new account costs and event emission.
        uint256 forward = c.value == 0 ? c.gasLimit : c.gasLimit - 2300;
        bytes memory data = c.data;
        if (gasleft() < uint256(c.gasLimit) * 64 / 63 + 80_000) revert InsufficientGas();
        (bool ok, bytes memory result) = target.call{gas: forward, value: c.value}(data);
        if (!ok || result.length != 0) revert CallFailed();
        emit Executed(e.origin, id, e.seq, target, c.value);
    }
}
