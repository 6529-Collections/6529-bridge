// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Asset20} from "../AssetTokens.sol";
import {BridgeAdmissions, BridgeRecords} from "./BridgeAdmissions.sol";
import {ConsumptionRegister} from "./ConsumptionRegister.sol";
import {Outbox} from "./Outbox.sol";

/// The creating gateway is Asset20's immutable vault. All amounts are base units.
contract GatewayToken is Asset20 {
    string public constant name = "Test Wrapped Network Currency";
    string public constant symbol = "twNET";
    uint8 public constant decimals = 18;
}

/// A single, fixed test line. No succession or configuration calls.
contract Gateway {
    ConsumptionRegister public immutable register;
    bytes32 public immutable lineId;
    uint128 public immutable cap;
    uint128 public immutable minimum;
    GatewayToken public token;

    uint128 public totalMinted;
    uint64 public sequence;
    uint256 public nextBurnBlock;
    // Unit-seconds retain fractional bucket refills without rounding up.
    uint256 private available;
    uint256 private lastMint;

    event LimitSet(uint8 indexed limit, uint128 value);
    event Burned(
        uint64 indexed seq, uint8 burnClass, uint128 amount, uint8 recipientKind, bytes32 recipient, address sender
    );

    error InvalidLine();
    error InvalidMint();
    error Unbacked();
    error CapExceeded();
    error TooSoon();
    error BelowMinimum();
    error InvalidSender();

    constructor(ConsumptionRegister closed, bytes32 issuer, uint128 supplyCap) {
        if (block.chainid != 31337 || issuer == 0 || supplyCap == 0 || supplyCap > 21e27) revert InvalidLine();
        BridgeAdmissions a = BridgeAdmissions(address(closed.admissions()));
        if (a.network() != closed.network() || address(a.checkpoints()) != address(closed.checkpoints())) {
            revert InvalidLine();
        }
        register = closed;
        lineId = issuer;
        cap = supplyCap;
        minimum = supplyCap < 1000 ? 1 : supplyCap / 1000;
    }

    /// The admitted remote token must be this gateway's first CREATE.
    function activate(BridgeAdmissions.Proof calldata proof) external {
        if (address(token) != address(0)) revert InvalidLine();
        BridgeRecords.Line memory l =
            BridgeAdmissions(address(register.admissions())).admit(address(register), lineId, proof);
        token = new GatewayToken();
        if (l.kind != 1 || l.remoteToken != address(token) || l.cap != cap) revert InvalidLine();
        available = uint256(cap) * 1 days;
        emit LimitSet(3, cap);
        emit LimitSet(5, minimum);
    }

    function execute(
        Outbox.Entry calldata entry,
        Outbox.Proof calldata proof,
        bytes calldata lineProof,
        uint64 transferNumber,
        address recipient,
        uint128 amount
    ) external {
        if (address(token) == address(0)) revert InvalidLine();
        if (
            entry.kind != 3 || entry.issuer != lineId || transferNumber == 0 || amount == 0
                || entry.policyHash
                    != keccak256(abi.encode(keccak256("6529.ProtocolRule.v1"), keccak256("BRIDGE_LINE"), bytes32(0)))
        ) revert InvalidMint();

        bytes32 hash = keccak256(abi.encode(keccak256("6529.OutboxMint.v1"), lineId, transferNumber, recipient, amount));
        // A failed backing check, bucket charge or mint reverts this consumption too.
        register.consume(entry, proof, hash, msg.sender);
        BridgeRecords.Line memory l = BridgeRecords.readLine(proof.blockRoot, lineId, lineProof);
        if (l.kind != 1 || l.status != 1 || l.account != address(this) || l.remoteToken != address(token)) {
            revert InvalidLine();
        }
        if (uint256(totalMinted) + amount + l.refunded > l.out) revert Unbacked();
        _charge(amount);
        totalMinted += amount;
        token.mint(recipient, 0, amount);
    }

    function _charge(uint128 amount) private {
        if (token.totalSupply() + amount > cap) revert CapExceeded();
        uint256 refill = block.timestamp - lastMint;
        uint256 full = uint256(cap) * 1 days;
        uint256 budget = refill >= 1 days ? full : available + refill * cap;
        if (budget > full) budget = full;
        uint256 charge = uint256(amount) * 1 days;
        if (charge > budget) revert CapExceeded();
        available = budget - charge;
        lastMint = block.timestamp;
    }

    function burnToReturn(uint128 amount) external {
        if (msg.sender != tx.origin || msg.sender == address(0)) revert InvalidSender();
        _burn(amount);
        emit Burned(sequence, 2, amount, 2, bytes32(uint256(uint160(msg.sender))), msg.sender);
    }

    function destroy(uint128 amount) external {
        _burn(amount);
        emit Burned(sequence, 3, amount, 0, bytes32(0), msg.sender);
    }

    function _burn(uint128 amount) private {
        if (address(token) == address(0)) revert InvalidLine();
        if (block.number < nextBurnBlock) revert TooSoon();
        uint256 bound = token.totalSupply() / 1000;
        if (bound == 0) bound = 1;
        if (amount < minimum && amount < bound) revert BelowMinimum();
        nextBurnBlock = block.number + 4;
        sequence++;
        token.burn(msg.sender, 0, amount);
    }
}
