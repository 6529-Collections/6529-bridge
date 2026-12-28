// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "../../src/r19/ICheckpoints.sol";
import {BridgeAdmissions, BridgeRecords} from "../../src/r19/BridgeAdmissions.sol";
import {ConsumptionRegister} from "../../src/r19/ConsumptionRegister.sol";
import {Outbox} from "../../src/r19/Outbox.sol";
import {Escrow, EscrowToken} from "../../src/r19/Escrow.sol";
import {OutboxFixture} from "../OutboxFixture.sol";

interface EscrowVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }
    function addr(uint256 key) external pure returns (address);
    function sign(uint256 key, bytes32 digest) external pure returns (uint8, bytes32, bytes32);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function readFile(string calldata path) external view returns (string memory);
    function parseJsonBytes(string calldata text, string calldata key) external pure returns (bytes memory);
    function parseJsonBytes32(string calldata text, string calldata key) external pure returns (bytes32);
    function deal(address owner, uint256 amount) external;
    function etch(address account, bytes calldata code) external;
    function warp(uint256 time) external;
    function roll(uint256 height) external;
    function prank(address sender) external;
    function prank(address sender, address origin) external;
    function expectRevert() external;
    function expectRevert(bytes4 selector) external;
}

contract Refuser {
    receive() external payable {
        revert();
    }
}

/// The roots in this test are fixed inputs, not evidence of finality.
abstract contract EscrowSetup is ICheckpoints {
    EscrowVm constant vm = EscrowVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    address constant ALICE = 0x1111111111111111111111111111111111111111;
    address constant BOB = 0x2222222222222222222222222222222222222222;
    address constant RELAYER = 0x3333333333333333333333333333333333333333;
    address constant CLOSED = 0x0101010101010101010101010101010101010101;
    address constant ESCROW = 0x0404040404040404040404040404040404040404;
    address constant TOKEN = 0x0606060606060606060606060606060606060606;
    bytes32 constant NETWORK = 0x0707070707070707070707070707070707070707070707070707070707070707;
    uint64 constant TIME = 1_800_000_000;

    string internal records;
    mapping(bytes32 => bool) private known;
    mapping(bytes32 => bytes32) internal outbox;
    bytes32 internal newest;
    bytes32 internal issuer;
    BridgeAdmissions internal admissions;
    ConsumptionRegister internal register;
    Escrow internal escrow;
    error Unknown();

    function latest(bytes32 network) external view returns (bytes32) {
        if (network != NETWORK || newest == 0) revert Unknown();
        return newest;
    }

    function checkpoint(bytes32 root) public view virtual returns (bytes32, bytes32, uint64, uint64, uint64) {
        if (!known[root] && outbox[root] == 0) revert Unknown();
        return (NETWORK, outbox[root], 100, TIME, TIME);
    }

    function pin(string memory row) internal returns (bytes32) {
        newest = vm.parseJsonBytes32(records, string.concat(row, ".blockRoot"));
        known[newest] = true;
        return newest;
    }

    function proof(string memory path) internal view returns (bytes memory) {
        return vm.parseJsonBytes(records, path);
    }

    function admission(string memory row) internal returns (BridgeAdmissions.Proof memory p) {
        p.blockRoot = pin(row);
        p.lineNumber = 4;
        p.contractProof = proof(string.concat(row, ".contractProof"));
        p.lineProof = proof(string.concat(row, ".lineProof"));
        p.ethLineProof = proof(string.concat(row, ".ethLineProof"));
        p.registerProof = proof(string.concat(row, ".registerProof"));
    }

    function prepare(address token) internal {
        records = vm.readFile("fixtures/r19/escrow/records.json");
        issuer = vm.parseJsonBytes32(records, ".lineId");
        vm.warp(TIME);
        vm.roll(99);
        admissions = new BridgeAdmissions(this, NETWORK);
        vm.etch(CLOSED, address(new ConsumptionRegister(this, NETWORK, admissions)).code);
        register = ConsumptionRegister(CLOSED);
        vm.etch(ESCROW, address(new Escrow(register, issuer, EscrowToken(token))).code);
        escrow = Escrow(ESCROW);
        vm.deal(ALICE, 3000);
    }

    function deposit(uint128 amount) internal {
        vm.prank(ALICE, ALICE);
        escrow.deposit{value: amount}();
    }

    // Separate synthetic single-entry roots for local boundary tests.
    function instruction(uint128 amount, uint64 index) internal returns (Outbox.Entry memory e, Outbox.Proof memory p) {
        e.index = index;
        e.kind = 4;
        e.issuerKind = 3;
        e.issuer = issuer;
        e.line = ESCROW;
        e.register = CLOSED;
        e.notBefore = TIME;
        e.expiresAt = TIME + 7 days;
        e.dataHash = keccak256(abi.encode(keccak256("6529.OutboxWithdraw.v1"), issuer, uint64(2), BOB, amount));
        bytes32 top = Outbox.entryId(NETWORK, 31337, e);
        p.count = index + 1;
        p.siblings = new bytes32[](index);
        if (index == 1) {
            p.siblings[0] = keccak256("previous");
            top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), p.siblings[0], top));
        }
        p.blockRoot = keccak256(abi.encode("fixture", top));
        outbox[p.blockRoot] = keccak256(abi.encode(keccak256("6529.OutboxRoot.v2"), p.count, top));
    }
}

contract EscrowTest is EscrowSetup {
    function setUp() public {
        prepare(address(0));
    }

    function activate() private {
        escrow.activate(admission(".admission"));
        vm.roll(100);
    }

    function testAdmissionIsAtomicAndChecksBothListings() public {
        vm.expectRevert(Escrow.NotActive.selector);
        deposit(100);
        BridgeAdmissions.Proof memory p = admission(".admission");
        vm.roll(98);
        vm.expectRevert(BridgeAdmissions.InvalidAdmission.selector);
        escrow.activate(p);
        vm.roll(99);
        bytes memory saved = p.registerProof;
        p.registerProof = p.ethLineProof;
        vm.expectRevert();
        escrow.activate(p);
        p.registerProof = saved;
        p.contractProof = proof(".token.contractProof");
        vm.expectRevert();
        escrow.activate(p);
        p = admission(".token");
        vm.expectRevert(Escrow.InvalidConfiguration.selector);
        escrow.activate(p);
        require(!admissions.admitted(CLOSED, ESCROW, issuer, 4));
        p = admission(".admission");
        vm.recordLogs();
        escrow.activate(p);
        EscrowVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 3);
        for (uint256 i = 1; i <= 2; i++) {
            require(logs[i].emitter == ESCROW && logs[i].topics[0] == keccak256("LimitSet(uint8,uint128)"));
            require(uint256(logs[i].topics[1]) == (i == 1 ? 1 : 5));
            require(abi.decode(logs[i].data, (uint128)) == (i == 1 ? 1000 : 1));
        }
        require(admissions.admitted(CLOSED, ESCROW, issuer, 4));
        require(!admissions.admitted(CLOSED, ESCROW, issuer, 3));
        vm.expectRevert(BridgeAdmissions.InvalidAdmission.selector);
        escrow.activate(p);
    }

    function testDepositLimitsAndPace() public {
        activate();
        vm.expectRevert(Escrow.InvalidRecord.selector);
        deposit(0);
        vm.expectRevert(Escrow.InvalidRecord.selector);
        vm.prank(ALICE, BOB);
        escrow.deposit{value: 100}();
        deposit(999);
        vm.roll(103);
        vm.expectRevert(Escrow.TooSoon.selector);
        deposit(1);
        vm.roll(104);
        vm.expectRevert(Escrow.InvalidRecord.selector);
        deposit(2);
        deposit(1);
        require(escrow.sequence() == 2 && escrow.owed() == 1000 && ESCROW.balance == 1000);
    }

    function testWithdrawAndConsumption() public {
        activate();
        (Outbox.Entry memory e, Outbox.Proof memory p, bytes32 root,,) = OutboxFixture.load(".entries[1]");
        outbox[p.blockRoot] = root;
        require(OutboxFixture.eventBlock("Deposited") == block.number);
        vm.recordLogs();
        deposit(100);
        vm.roll(OutboxFixture.eventBlock("ConsumedWithdraw"));
        vm.prank(RELAYER);
        escrow.withdraw(e, p, 2, BOB, 15);
        EscrowVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 3);
        OutboxFixture.checkCarried("Deposited", 4, logs[0].emitter, logs[0].topics, logs[0].data);
        OutboxFixture.checkCarried("ConsumedWithdraw", 1, logs[1].emitter, logs[1].topics, logs[1].data);
        require(BOB.balance == 15 && ESCROW.balance == 85 && escrow.owed() == 85);
        require(escrow.reserved() == 0 && register.consumed(ESCROW, 1));
        vm.roll(104);
        vm.expectRevert(ConsumptionRegister.AlreadyConsumed.selector);
        escrow.withdraw(e, p, 2, BOB, 15);
    }

    function testExclusiveExpiryAndWrongRecipient() public {
        activate();
        deposit(100);
        (Outbox.Entry memory e, Outbox.Proof memory p) = instruction(15, 0);
        vm.expectRevert(ConsumptionRegister.InvalidEntry.selector);
        escrow.withdraw(e, p, 2, ALICE, 15);
        vm.warp(e.expiresAt);
        vm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        escrow.withdraw(e, p, 2, BOB, 15);
        require(!register.consumed(ESCROW, 0) && escrow.owed() == 100);
    }

    function testRefusalConsumesButReservesAnExclusivePull() public {
        activate();
        deposit(100);
        (Outbox.Entry memory e, Outbox.Proof memory p) = instruction(15, 0);
        vm.etch(BOB, address(new Refuser()).code);
        escrow.withdraw(e, p, 2, BOB, 15);
        require(register.consumed(ESCROW, 0) && escrow.owed() == 85 && escrow.reserved() == 15);
        require(ESCROW.balance == 100 && escrow.pullBalance(BOB) == 15);
        vm.expectRevert(Escrow.InvalidRecord.selector);
        escrow.pull();
        vm.expectRevert(Escrow.TransferFailed.selector);
        vm.prank(BOB);
        escrow.pull();
        vm.etch(BOB, hex"");
        vm.prank(BOB);
        escrow.pull();
        require(ESCROW.balance == 85 && BOB.balance == 15 && escrow.reserved() == 0);
        vm.expectRevert(Escrow.InvalidRecord.selector);
        vm.prank(BOB);
        escrow.pull();
    }

    function testShortfallHaltsDepositsAndSplitsPayments() public {
        activate();
        deposit(100);
        vm.deal(ESCROW, 60);
        vm.roll(104);
        vm.expectRevert(Escrow.InvalidRecord.selector);
        deposit(1);
        (Outbox.Entry memory e, Outbox.Proof memory p) = instruction(15, 0);
        escrow.withdraw(e, p, 2, BOB, 15);
        require(escrow.owed() == 85 && ESCROW.balance == 51 && BOB.balance == 9);
    }

    function testBucketRefillsAndConsumptionRollsBack() public {
        activate();
        deposit(1000);
        (Outbox.Entry memory e, Outbox.Proof memory p) = instruction(1000, 0);
        escrow.withdraw(e, p, 2, BOB, 1000);
        vm.roll(104);
        deposit(100);
        (e, p) = instruction(100, 1);
        vm.warp(TIME + 12 hours - 1);
        vm.expectRevert(Escrow.BucketEmpty.selector);
        escrow.withdraw(e, p, 2, BOB, 100);
        require(!register.consumed(ESCROW, 1) && escrow.owed() == 100);
        vm.warp(TIME + 12 hours);
        escrow.withdraw(e, p, 2, BOB, 100);
        require(BOB.balance == 1100 && ESCROW.balance == 0);
    }

    function twoDeposits() private {
        activate();
        deposit(100);
        vm.roll(OutboxFixture.eventBlock("SkippedDeposit"));
        vm.recordLogs();
        deposit(10);
        EscrowVm.Log[] memory logs = vm.getRecordedLogs();
        OutboxFixture.checkCarried("SkippedDeposit", 4, logs[0].emitter, logs[0].topics, logs[0].data);
        vm.roll(OutboxFixture.eventBlock("DepositRefunded"));
    }

    function testSkipRefundOncePaidToSender() public {
        twoDeposits();
        bytes32 root = pin(".skipped");
        bytes memory skip = proof(".skipped.skipProof");
        vm.recordLogs();
        vm.prank(RELAYER);
        escrow.refundSkipped(2, root, skip);
        EscrowVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 2);
        OutboxFixture.checkCarried("DepositRefunded", 4, logs[0].emitter, logs[0].topics, logs[0].data);
        require(escrow.owed() == 100 && ESCROW.balance == 100 && ALICE.balance == 2900);
        vm.expectRevert(Escrow.NotRefundable.selector);
        escrow.refundSkipped(2, root, skip);
        vm.expectRevert();
        escrow.refundSkipped(1, root, skip);
    }

    function testUnseenRequiresLatestSameRootStrictDeadlineAndSequence() public {
        twoDeposits();
        pin(".deadline");
        bytes memory line = proof(".deadline.lineProof");
        bytes memory input = proof(".deadline.inputProof");
        vm.expectRevert(Escrow.NotRefundable.selector);
        escrow.refundUnseen(2, line, input);
        pin(".pending");
        input = proof(".pending.inputProof");
        vm.expectRevert();
        escrow.refundUnseen(2, line, input);
        line = proof(".pending.lineProof");
        vm.expectRevert(Escrow.NotRefundable.selector);
        escrow.refundUnseen(1, line, input);
        escrow.refundUnseen(2, line, input);
        require(ALICE.balance == 2900 && ESCROW.balance == 100);
        vm.roll(50_514);
        bytes32 root = pin(".skipped");
        bytes memory skip = proof(".skipped.skipProof");
        vm.expectRevert(Escrow.NotRefundable.selector);
        escrow.refundSkipped(2, root, skip);
    }

    function testRefundPaceAndShortfall() public {
        activate();
        deposit(100);
        vm.roll(104);
        deposit(10);
        vm.roll(108);
        deposit(10);
        vm.deal(ESCROW, 60);
        vm.roll(50_510);
        pin(".delayed");
        bytes memory line = proof(".delayed.lineProof");
        bytes memory input = proof(".delayed.inputProof");
        escrow.refundUnseen(2, line, input);
        vm.roll(50_517);
        vm.expectRevert(Escrow.TooSoon.selector);
        escrow.refundUnseen(3, line, input);
        vm.roll(50_518);
        escrow.refundUnseen(3, line, input);
        require(escrow.owed() == 100 && ESCROW.balance == 50 && ALICE.balance == 2890);
    }

    function testCreditedOrMissingEvidenceCannotRefund() public {
        twoDeposits();
        bytes32 root = pin(".credited");
        bytes memory line = proof(".credited.lineProof");
        bytes memory input = proof(".credited.inputProof");
        bytes memory absent = proof(".credited.skipProof");
        vm.expectRevert(BridgeRecords.InvalidRecord.selector);
        escrow.refundSkipped(2, root, absent);
        vm.expectRevert(Escrow.NotRefundable.selector);
        escrow.refundUnseen(2, line, input);
        vm.expectRevert();
        escrow.refundUnseen(2, line, "");
        require(escrow.owed() == 110 && ESCROW.balance == 110);
    }
}

/// Test-only six-decimal token with EIP-2612 signatures and selectable
/// transfer failure modes. All ledger arithmetic uses base units.
contract EscrowPermitToken is EscrowToken {
    uint8 public constant decimals = 6;
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;
    mapping(address => uint256) public nonces;
    bool private fail;
    bool private charge;

    function mint(address owner, uint256 amount) external {
        balanceOf[owner] += amount;
    }

    function mode(bool failTransfer, bool chargeFee) external {
        fail = failTransfer;
        charge = chargeFee;
    }

    function digest(address owner, address spender, uint256 amount, uint256 deadline) public view returns (bytes32) {
        bytes32 domain = keccak256(
            abi.encode(
                keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
                keccak256("Test token"),
                keccak256("1"),
                block.chainid,
                address(this)
            )
        );
        bytes32 message = keccak256(
            abi.encode(
                keccak256("Permit(address owner,address spender,uint256 value,uint256 nonce,uint256 deadline)"),
                owner,
                spender,
                amount,
                nonces[owner],
                deadline
            )
        );
        return keccak256(abi.encodePacked(hex"1901", domain, message));
    }

    function permit(address owner, address spender, uint256 amount, uint256 deadline, uint8 v, bytes32 r, bytes32 s)
        external
    {
        require(block.timestamp <= deadline && owner != address(0));
        require(ecrecover(digest(owner, spender, amount, deadline), v, r, s) == owner);
        ++nonces[owner];
        allowance[owner][spender] = amount;
    }

    function transferFrom(address owner, address to, uint256 amount) external returns (bool) {
        allowance[owner][msg.sender] -= amount;
        return move(owner, to, amount);
    }

    function transfer(address to, uint256 amount) external returns (bool) {
        return move(msg.sender, to, amount);
    }

    function move(address from, address to, uint256 amount) private returns (bool) {
        if (fail) return false;
        balanceOf[from] -= amount;
        balanceOf[to] += charge ? amount - 1 : amount;
        return true;
    }
}

contract EscrowTokenTest is EscrowSetup {
    EscrowPermitToken private token;
    address private owner;
    uint256 private constant TEST_KEY = 0xA11CE;

    function setUp() public {
        vm.etch(TOKEN, address(new EscrowPermitToken()).code);
        prepare(TOKEN);
        token = EscrowPermitToken(TOKEN);
        owner = vm.addr(TEST_KEY);
        token.mint(owner, 100);
        escrow.activate(admission(".token"));
        vm.roll(100);
    }

    function permitDeposit(bool submitFirst) private {
        uint256 deadline = block.timestamp + 5 minutes;
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(TEST_KEY, token.digest(owner, ESCROW, 100, deadline));
        if (submitFirst) token.permit(owner, ESCROW, 100, deadline, v, r, s);
        vm.prank(owner, owner);
        escrow.depositToken(100, deadline, v, r, s);
    }

    function testTokenRoundTripUsesValidatorRootAndBaseUnits() public {
        vm.recordLogs();
        permitDeposit(false);
        require(token.decimals() == 6 && token.balanceOf(ESCROW) == 100 && escrow.owed() == 100);
        require(token.allowance(owner, ESCROW) == 0 && token.nonces(owner) == 1);
        Outbox.Entry memory e;
        e.kind = 4;
        e.issuerKind = 3;
        e.issuer = issuer;
        e.line = ESCROW;
        e.register = CLOSED;
        e.notBefore = TIME;
        e.expiresAt = TIME + 7 days;
        e.origin = keccak256("test token withdrawal");
        e.policyHash = keccak256(abi.encode(keccak256("6529.ProtocolRule.v1"), keccak256("BRIDGE_LINE"), bytes32(0)));
        e.dataHash = keccak256(abi.encode(keccak256("6529.OutboxWithdraw.v1"), issuer, uint64(1), BOB, uint128(15)));
        Outbox.Proof memory p;
        p.count = 1;
        p.blockRoot = keccak256("token withdrawal");
        outbox[p.blockRoot] = vm.parseJsonBytes32(records, ".tokenFlow.root");
        vm.roll(OutboxFixture.eventBlock("ConsumedWithdraw"));
        vm.prank(RELAYER);
        escrow.withdraw(e, p, 1, BOB, 15);
        EscrowVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 3);
        require(keccak256(logs[0].data) == keccak256(proof(".tokenFlow.depositData")));
        require(keccak256(logs[1].data) == keccak256(proof(".tokenFlow.consumedData")));
        require(escrow.owed() == 85 && token.balanceOf(ESCROW) == 85 && token.balanceOf(BOB) == 15);
    }

    function testExactPermitAndFailedTransfersRollBack() public {
        uint256 deadline = block.timestamp + 5 minutes;
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(TEST_KEY, token.digest(owner, ESCROW, 100, deadline));
        token.mode(false, true);
        vm.expectRevert(Escrow.TransferFailed.selector);
        vm.prank(owner, owner);
        escrow.depositToken(100, deadline, v, r, s);
        token.mode(true, false);
        vm.expectRevert(Escrow.TransferFailed.selector);
        vm.prank(owner, owner);
        escrow.depositToken(100, deadline, v, r, s);
        require(token.nonces(owner) == 0 && escrow.sequence() == 0 && token.balanceOf(owner) == 100);
        token.mode(false, false);
        permitDeposit(true);
        require(token.allowance(owner, ESCROW) == 0 && token.nonces(owner) == 1);
        (Outbox.Entry memory e, Outbox.Proof memory p) = instruction(15, 0);
        token.mode(true, false);
        vm.expectRevert(Escrow.TransferFailed.selector);
        escrow.withdraw(e, p, 2, BOB, 15);
        token.mode(false, true);
        vm.expectRevert(Escrow.TransferFailed.selector);
        escrow.withdraw(e, p, 2, BOB, 15);
        require(!register.consumed(ESCROW, 0) && token.balanceOf(ESCROW) == 100 && escrow.owed() == 100);
        token.mode(false, false);
        escrow.withdraw(e, p, 2, BOB, 15);
        require(register.consumed(ESCROW, 0) && token.balanceOf(ESCROW) == 85 && token.balanceOf(BOB) == 15);
    }
}
