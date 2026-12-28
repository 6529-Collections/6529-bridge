// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {BridgeAdmissions, BridgeRecords} from "./BridgeAdmissions.sol";
import {ConsumptionRegister} from "./ConsumptionRegister.sol";
import {Outbox} from "./Outbox.sol";

interface EscrowToken {
    function balanceOf(address owner) external view returns (uint256);
    function allowance(address owner, address spender) external view returns (uint256);
    function permit(address owner, address spender, uint256 amount, uint256 deadline, uint8 v, bytes32 r, bytes32 s)
        external;
    function transferFrom(address owner, address to, uint256 amount) external returns (bool);
    function transfer(address to, uint256 amount) external returns (bool);
}

/// Local W1-W18 experiment. Each deployment backs a single synthetic asset
/// in its own base units. No successor, adjustable limit or treasury call.
contract Escrow {
    struct Deposit {
        address sender;
        uint64 deadline;
        uint128 amount;
    }

    uint128 public constant CAP = 1000;
    uint128 public constant MINIMUM = 1;
    uint64 public constant DEADLINE_BLOCKS = 50_400;
    // Five days of refill. A single record can use the whole bucket.
    uint256 private constant DAILY = CAP / 5;

    ConsumptionRegister public immutable register;
    BridgeAdmissions public immutable admissions;
    EscrowToken public immutable token;
    bytes32 public immutable lineId;

    bool public active;
    uint64 public sequence;
    uint256 public nextDepositBlock;
    uint256 public nextRefundBlock;
    mapping(uint64 => Deposit) public deposits;

    uint128 public owed;
    uint256 public reserved;
    mapping(address => uint256) public pullBalance;
    uint256 private bucket;
    uint256 private refreshed;
    bool private entered;

    error InvalidConfiguration();
    error NotActive();
    error InvalidRecord();
    error TooSoon();
    error TransferFailed();
    error NotRefundable();
    error BucketEmpty();
    error Reentered();

    event LimitSet(uint8 indexed limit, uint128 value);
    event Deposited(
        uint64 indexed seq, uint128 amount, uint8 recipientKind, bytes32 recipient, uint64 deadlineBlock, address sender
    );
    event DepositRefunded(uint256 indexed depositRef);
    event Payment(address indexed recipient, uint128 nominal, uint128 paid, bool deferred);
    event Pulled(address indexed recipient, uint256 amount);

    constructor(ConsumptionRegister closed, bytes32 issuer, EscrowToken asset) {
        if (block.chainid != 31337 || issuer == 0 || (address(asset) != address(0) && address(asset).code.length == 0))
        {
            revert InvalidConfiguration();
        }
        register = closed;
        admissions = BridgeAdmissions(address(closed.admissions()));
        if (
            address(admissions) == address(0) || admissions.network() != closed.network()
                || address(admissions.checkpoints()) != address(closed.checkpoints())
        ) revert InvalidConfiguration();
        lineId = issuer;
        token = asset;
    }

    modifier live() {
        if (!active || block.chainid != 31337) revert NotActive();
        if (entered) revert Reentered();
        entered = true;
        _;
        entered = false;
    }

    function activate(BridgeAdmissions.Proof calldata proof) external {
        BridgeRecords.Line memory l = admissions.admit(address(register), lineId, proof);
        if (l.kind != 2 || l.remoteToken != address(token) || l.cap != CAP || l.minAmount != MINIMUM) {
            revert InvalidConfiguration();
        }
        active = true;
        bucket = CAP * 1 days;
        refreshed = block.timestamp;
        emit LimitSet(1, CAP);
        emit LimitSet(5, MINIMUM);
    }

    function deposit() external payable live {
        if (address(token) != address(0) || msg.value > CAP) revert InvalidRecord();
        _deposit(uint128(msg.value), address(this).balance - msg.value);
    }

    /// EIP-2612 and exact transfers only. A permit mined separately is
    /// usable only for this sender's exact amount, consumed in full.
    function depositToken(uint128 amount, uint256 deadline, uint8 v, bytes32 r, bytes32 s) external live {
        if (address(token) == address(0) || deadline < block.timestamp || deadline > block.timestamp + 10 minutes) {
            revert InvalidRecord();
        }
        uint256 beforeBalance = token.balanceOf(address(this));
        try token.permit(msg.sender, address(this), amount, deadline, v, r, s) {}
        catch {
            if (token.allowance(msg.sender, address(this)) != amount) revert TransferFailed();
        }
        if (
            token.allowance(msg.sender, address(this)) != amount
                || !token.transferFrom(msg.sender, address(this), amount)
                || token.allowance(msg.sender, address(this)) != 0
                || token.balanceOf(address(this)) != beforeBalance + amount
        ) revert TransferFailed();
        _deposit(amount, beforeBalance);
    }

    function _deposit(uint128 amount, uint256 beforeBalance) private {
        if (block.number < nextDepositBlock) revert TooSoon();
        if (
            msg.sender != tx.origin || amount < MINIMUM || amount > CAP - owed
                || beforeBalance < uint256(owed) + reserved || block.number > type(uint64).max - DEADLINE_BLOCKS
        ) revert InvalidRecord();
        nextDepositBlock = block.number + 4;
        uint64 deadline = uint64(block.number) + DEADLINE_BLOCKS;
        owed += amount;
        deposits[++sequence] = Deposit(msg.sender, deadline, amount);
        emit Deposited(sequence, amount, 2, bytes32(uint256(uint160(msg.sender))), deadline, msg.sender);
    }

    function withdraw(Outbox.Entry calldata e, Outbox.Proof calldata proof, uint64 n, address recipient, uint128 amount)
        external
        live
    {
        if (e.kind != 4 || e.issuer != lineId || recipient == address(0) || amount == 0 || n == 0) {
            revert InvalidRecord();
        }
        bytes32 payload = keccak256(abi.encode(keccak256("6529.OutboxWithdraw.v1"), lineId, n, recipient, amount));
        register.consume(e, proof, payload, msg.sender);
        _pay(recipient, amount);
    }

    function refundSkipped(uint64 seq, bytes32 root, bytes calldata skipProof) external live {
        (bytes32 network,,,,) = register.checkpoints().checkpoint(root);
        if (network != register.network()) revert NotRefundable();
        bytes calldata v = BridgeRecords.record(root, abi.encodePacked(hex"1606", lineId, uint8(0), seq), skipProof, 5);
        if (bytes32(skipProof[38:70]) != network || v[4] == 0 || uint8(v[4]) > 6) revert NotRefundable();
        _refund(seq);
    }

    function refundUnseen(uint64 seq, bytes calldata lineProof, bytes calldata inputProof) external live {
        bytes32 root = register.checkpoints().latest(register.network());
        (bytes32 network,,,,) = register.checkpoints().checkpoint(root);
        if (network != register.network()) revert NotRefundable();
        BridgeRecords.Line memory l = BridgeRecords.readLine(root, lineId, lineProof);
        bytes calldata input = BridgeRecords.record(root, hex"0e0500", inputProof, 140);
        if (
            bytes32(lineProof[38:70]) != network || l.account != address(this) || l.seen >= seq
                || uint64(bytes8(input[12:20])) <= deposits[seq].deadline
        ) {
            revert NotRefundable();
        }
        _refund(seq);
    }

    function _refund(uint64 seq) private {
        Deposit memory d = deposits[seq];
        if (d.sender == address(0)) revert NotRefundable();
        if (block.number < nextRefundBlock) revert TooSoon();
        nextRefundBlock = block.number + 8;
        delete deposits[seq];
        emit DepositRefunded(seq);
        _pay(d.sender, d.amount);
    }

    function _pay(address recipient, uint128 amount) private {
        if (amount > owed) revert InvalidRecord();
        // Keep fractional refill across calls. Charge nominal units even
        // when the escrow is short. Set-aside ETH belongs to its recipient.
        uint256 available = bucket + (block.timestamp - refreshed) * DAILY;
        if (available > CAP * 1 days) available = CAP * 1 days;
        uint256 charge = uint256(amount) * 1 days;
        if (available < charge) revert BucketEmpty();
        bucket = available - charge;
        refreshed = block.timestamp;
        bool eth = address(token) == address(0);
        uint256 have = eth ? address(this).balance - reserved : token.balanceOf(address(this));
        uint128 paid = have >= owed ? amount : uint128(have * amount / owed);
        owed -= amount;
        bool deferred;
        if (paid != 0 && eth) {
            (bool ok,) = recipient.call{value: paid, gas: 50_000}("");
            if (!ok) {
                reserved += paid;
                pullBalance[recipient] += paid;
                deferred = true;
            }
        } else if (paid != 0) {
            uint256 beforeBalance = token.balanceOf(recipient);
            if (
                !token.transfer(recipient, paid) || token.balanceOf(recipient) != beforeBalance + paid
                    || token.balanceOf(address(this)) != have - paid
            ) revert TransferFailed();
        }
        emit Payment(recipient, amount, paid, deferred);
    }

    function pull() external live {
        uint256 amount = pullBalance[msg.sender];
        if (amount == 0) revert InvalidRecord();
        delete pullBalance[msg.sender];
        reserved -= amount;
        (bool ok,) = msg.sender.call{value: amount}("");
        if (!ok) revert TransferFailed();
        emit Pulled(msg.sender, amount);
    }
}
