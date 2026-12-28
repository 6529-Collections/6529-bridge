// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Escrow} from "../../src/r19/Escrow.sol";
import {Outbox} from "../../src/r19/Outbox.sol";
import {EscrowSetup, EscrowVm, EscrowPermitToken} from "./Escrow.t.sol";
import {InvariantTargets} from "../InvariantTargets.sol";

contract EtherPayee {
    bool private refuse = true;

    function collect(Escrow line, bool accept) external returns (bool ok) {
        refuse = !accept;
        (ok,) = address(line).call(abi.encodeCall(line.pull, ()));
        refuse = true;
    }

    receive() external payable {
        require(!refuse);
    }
}

/// Fixed synthetic instructions exercise admission, consumption and payment together.
/// The checkpoint stub supplies the list root. No source execution or finality is implied.
abstract contract EscrowBook {
    EscrowVm internal constant vm = EscrowVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    Escrow internal immutable line;
    address internal immutable sender;
    uint64 internal immutable start;
    bytes32 public immutable root;
    bytes32[128] private tree;
    address[3] internal recipients;
    uint256[3] internal delivered;
    uint256[3] internal credit;
    uint256 internal constant FUND = 1_000_000;

    uint256 internal funded;
    uint256 internal released;
    uint256 internal refunded;
    uint256 internal refundPayment;
    uint256 internal loss;
    uint256 internal writtenOff;
    uint64 internal count;
    uint256 internal nextDeposit;
    uint256 internal nextConsume;
    uint256 internal used;
    mapping(uint64 => uint128) internal receipts;
    mapping(uint64 => uint64) internal deadlines;

    // One unit per 432 seconds. Store the time the bucket will be full so sub-unit
    // remainders survive multiple payments and the bucket stops at capacity.
    uint256 internal fullAt;

    constructor(Escrow target, address owner) {
        line = target;
        sender = owner;
        start = uint64(block.timestamp);
        recipients = [address(0xB00), address(new EtherPayee()), address(new EtherPayee())];
        bytes32 network = target.register().network();
        for (uint64 i; i < 64; ++i) {
            tree[64 + i] = Outbox.entryId(network, 31337, entry(i));
        }
        for (uint256 i = 63; i > 0; --i) {
            tree[i] = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), tree[2 * i], tree[2 * i + 1]));
        }
        root = keccak256(abi.encode(keccak256("6529.OutboxRoot.v2"), uint32(64), tree[1]));
    }

    function units(uint64 i) internal pure returns (uint128) {
        // Include a full bucket, dust, and partial withdrawals.
        if (i == 0) return 1000;
        return [uint128(100), 1, 10, 77, 200, 399][(i - 1) % 6];
    }

    function entry(uint64 i) private view returns (Outbox.Entry memory e) {
        e.index = i;
        e.kind = 4;
        e.issuerKind = 3;
        e.issuer = line.lineId();
        e.register = address(line.register());
        e.line = address(line);
        e.notBefore = start;
        e.noticeSec = i % 4 == 3 ? 60 : 0;
        e.expiresAt = i % 4 == 3 ? start + 1 hours : start + 365 days;
        e.dataHash =
            keccak256(abi.encode(keccak256("6529.OutboxWithdraw.v1"), e.issuer, i + 1, recipients[i % 3], units(i)));
    }

    function advance(uint8 blocks, uint32 elapsed) public {
        vm.roll(block.number + blocks % 12);
        vm.warp(block.timestamp + elapsed % 6 days);
    }

    function nominal() internal view returns (uint256) {
        return funded - released - refunded;
    }

    function amountFor(uint128 n) internal view returns (uint128) {
        return n % 3 == 0 ? uint128(1000 - nominal()) : n % 1002;
    }

    function mayDeposit(uint128 n) internal view returns (bool) {
        return n > 0 && nominal() + n <= 1000 && loss == writtenOff && block.number >= nextDeposit;
    }

    function record(uint128 n) internal {
        funded += n;
        receipts[++count] = n;
        deadlines[count] = uint64(block.number + 50400);
        nextDeposit = block.number + 4;
    }

    function mayRelease(uint128 n) internal view returns (bool) {
        return n <= nominal() && fullAt + n * 432 <= block.timestamp + 5 days;
    }

    function charge(uint128 n) internal returns (uint256) {
        // Track the rounded-up share of the deficit separately from the nominal
        // release. Deferred claims never participate in a later loss.
        uint256 unpaid = ((loss - writtenOff) * n + nominal() - 1) / nominal();
        writtenOff += unpaid;
        if (fullAt < block.timestamp) fullAt = block.timestamp;
        fullAt += n * 432;
        return n - unpaid;
    }

    function tokenMode(uint8) internal virtual returns (bool) {
        return true;
    }

    function release(uint64 index, uint8 mode, uint8 tokenFault) public {
        uint64 i = index % 64;
        Outbox.Entry memory e = entry(i);
        Outbox.Proof memory p;
        p.blockRoot = root;
        p.count = 64;
        p.siblings = new bytes32[](6);
        uint256 pos = 64 + i;
        for (uint256 k; k < 6; ++k) {
            p.siblings[k] = tree[pos ^ 1];
            pos >>= 1;
        }
        uint128 n = units(i);
        address target = recipients[i % 3];
        uint8 variant = mode % 16;
        if (variant == 1) target = recipients[(i + 1) % 3];
        if (variant == 2) e.register = address(this);
        if (variant == 3) e.line = sender;
        uint256 bit = uint256(1) << i;
        bool valid = tokenMode(tokenFault) && (variant == 0 || variant > 3) && used & bit == 0
            && block.number >= nextConsume && mayRelease(n)
            && (i % 4 != 3 || (block.timestamp >= start + 60 && block.timestamp < start + 1 hours))
            && block.timestamp < start + 365 days;
        (bool ok,) = address(line).call(abi.encodeCall(line.withdraw, (e, p, i + 1, target, n)));
        require(ok == valid, "payment outcome");
        if (valid) {
            uint256 paid = charge(n);
            released += n;
            if (i % 3 != 0 && address(line.token()) == address(0)) credit[i % 3] += paid;
            else delivered[i % 3] += paid;
            used |= bit;
            nextConsume = block.number + 2;
        }
        checkIndex(i);
    }

    function balance(address who) internal view returns (uint256) {
        return address(line.token()) == address(0) ? who.balance : line.token().balanceOf(who);
    }

    function checkLedger() external view {
        require(line.owed() == nominal() && nominal() <= 1000, "nominal");
        uint256 cash = balance(address(line));
        require(cash == nominal() + line.reserved() + writtenOff - loss, "backing");
        require(balance(sender) == FUND - funded + refundPayment, "depositor");
        for (uint256 i; i < 3; ++i) {
            cash += balance(recipients[i]);
        }
        require(cash + loss + refundPayment == funded, "conservation");
    }

    function checkRecipients() external view {
        for (uint256 i; i < 3; ++i) {
            require(balance(recipients[i]) == delivered[i], "recipient");
            require(line.pullBalance(recipients[i]) == credit[i], "pull owner");
        }
    }

    function checkRecord(uint64 i) internal view {
        (address depositor, uint64 deadline, uint128 n) = line.deposits(i);
        if (i == 0 || i > count || (i == 2 && refunded != 0)) {
            require(depositor == address(0) && n == 0 && deadline == 0, "closed");
        } else {
            require(depositor == sender && deadline == deadlines[i] && n == receipts[i], "deposit");
        }
    }

    function checkDeposits() external view {
        require(line.sequence() == count && line.nextDepositBlock() == nextDeposit, "deposit pace");
        checkRecord(count);
        checkRecord(count + 1);
    }

    function checkIndex(uint64 i) private view {
        require(line.register().consumed(address(line), i) == (used & (uint256(1) << i) != 0), "consumption");
        require(!line.register().consumed(sender, i), "other line");
    }

    function checkRegister() external view {
        require(line.register().nextBlock() == nextConsume, "register pace");
        require(fullAt <= block.timestamp + 5 days, "bucket");
    }

    function checkHistory() external view {
        for (uint64 i; i < 64; ++i) {
            checkIndex(i);
        }
        for (uint64 j = 1; j <= count; ++j) {
            checkRecord(j);
        }
    }
}

contract EtherEscrowBook is EscrowBook {
    bytes32 private immutable skipRoot;
    bytes private skipProof;
    uint256 private refundBlock;

    constructor(Escrow target, address owner, bytes32 skipped, bytes memory proof) EscrowBook(target, owner) {
        skipRoot = skipped;
        skipProof = proof;
        vm.deal(owner, FUND);
    }

    function fund(uint128 seed) public {
        uint128 amount = amountFor(seed);
        vm.prank(sender, sender);
        (bool ok,) = address(line).call{value: amount}(abi.encodeCall(line.deposit, ()));
        require(ok == mayDeposit(amount), "ether deposit");
        if (ok) record(amount);
    }

    // Remove only unreserved backing to model a pre-existing loss. Once
    // claims have been deferred this must leave their full face value intact.
    function impair(uint128 seed) external {
        uint256 amount = seed % (nominal() + writtenOff - loss + 1);
        loss += amount;
        vm.deal(address(line), address(line).balance - amount);
    }

    function collect(bool second, bool accept) public {
        uint256 i = second ? 2 : 1;
        bool ok = EtherPayee(payable(recipients[i])).collect(line, accept);
        require(ok == (accept && credit[i] > 0), "pull outcome");
        if (ok) {
            delivered[i] += credit[i];
            credit[i] = 0;
        }
    }

    function refund(bool wrongSequence) public {
        uint128 n = receipts[2];
        bool valid = !wrongSequence && n != 0 && refunded == 0 && mayRelease(n);
        (bool ok,) =
            address(line).call(abi.encodeCall(line.refundSkipped, (wrongSequence ? 1 : 2, skipRoot, skipProof)));
        require(ok == valid, "refund outcome");
        if (valid) {
            refundPayment = charge(n);
            refunded = n;
            refundBlock = block.number + 8;
        }
    }

    function checkRefund() external view {
        checkRecord(1);
        checkRecord(2);
        checkRecord(3);
        require(line.nextRefundBlock() == refundBlock, "refund pace");
        require(sender.balance == FUND - funded + refundPayment, "refund recipient");
    }

    function checkClaims() external view {
        require(credit[1] + credit[2] == line.reserved(), "reserve");
        require(line.reserved() <= address(line).balance, "collectible");
        require(
            line.pullBalance(recipients[1]) == credit[1] && line.pullBalance(recipients[2]) == credit[2], "exclusive"
        );
    }
}

contract TokenEscrowBook is EscrowBook {
    EscrowPermitToken private immutable asset;
    uint256 private permits;
    uint256 private allowed;

    constructor(Escrow target, address owner) EscrowBook(target, owner) {
        asset = EscrowPermitToken(address(target.token()));
        asset.mint(owner, FUND);
    }

    function tokenMode(uint8 fault) internal override returns (bool) {
        asset.mode(fault % 8 == 1, fault % 8 == 2);
        return fault % 8 != 1 && fault % 8 != 2;
    }

    function fund(uint128 seed, uint8 timing, bool premined, uint8 fault) public {
        uint128 amount = amountFor(seed);
        uint256 deadline = block.timestamp + 600;
        if (timing % 8 == 1) deadline = block.timestamp - 1;
        if (timing % 8 == 2) deadline++;
        if (timing % 8 == 3) deadline = block.timestamp;
        bool valid = tokenMode(fault) && timing % 8 != 1 && timing % 8 != 2 && mayDeposit(amount);
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(0xA11CE, asset.digest(sender, address(line), amount, deadline));
        bool mined = premined && timing % 8 != 1;
        if (mined) {
            asset.permit(sender, address(line), amount, deadline, v, r, s);
            ++permits;
            allowed = amount;
        }
        vm.prank(sender, sender);
        (bool ok,) = address(line).call(abi.encodeCall(line.depositToken, (amount, deadline, v, r, s)));
        require(ok == valid, "token deposit");
        if (valid) {
            record(amount);
            if (!mined) ++permits;
            allowed = 0;
        }
    }

    function checkPermit() external view {
        require(asset.nonces(sender) == permits && asset.allowance(sender, address(line)) == allowed, "permit");
        require(asset.balanceOf(sender) == FUND - funded && asset.balanceOf(address(line)) == nominal(), "exact token");
        require(line.reserved() == 0, "token reserve");
    }
}

abstract contract EscrowModel is EscrowSetup, InvariantTargets {
    EscrowBook internal book;

    function targetContracts() external view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = address(book);
    }

    function afterInvariant() public virtual {
        book.checkHistory();
        book.checkDeposits();
        book.checkLedger();
        book.checkRecipients();
        book.checkRegister();
    }
}

contract EtherEscrowModelTest is EscrowModel {
    EtherEscrowBook private eth;

    function setUp() external {
        prepare(address(0));
        escrow.activate(admission(".admission"));
        eth = new EtherEscrowBook(escrow, ALICE, pin(".skipped"), proof(".skipped.skipProof"));
        book = eth;
        outbox[book.root()] = book.root();
        vm.roll(100);
        // Deposit 2 matches the fixed skip record. Start every random trace
        // after a destination mismatch, a retry, a replay and two deferrals.
        eth.fund(100);
        eth.advance(4, 0);
        eth.fund(10);
        eth.advance(4, 0);
        eth.fund(200);
        eth.release(1, 1, 0);
        eth.release(1, 0, 0);
        eth.advance(2, 0);
        eth.release(1, 0, 0);
        eth.release(2, 0, 0);
        require(escrow.owed() == 209 && escrow.reserved() == 101);
    }

    function invariant_NominalDepositsEqualOwedPlusReleases() external view {
        book.checkLedger();
    }

    function invariant_OnlyTheBoundRecipientReceivesValue() external view {
        book.checkRecipients();
    }

    function invariant_DepositSequenceDeadlineAndCooldown() external view {
        book.checkDeposits();
    }

    function invariant_ConsumptionAndPacingCommitWithPayment() external view {
        book.checkRegister();
    }

    function invariant_ReservedEtherMatchesExclusivePullClaims() external view {
        eth.checkClaims();
    }

    function invariant_SkipRefundDeletesOnlyTheSkippedDeposit() external view {
        eth.checkRefund();
    }

    function testLossAndRefundCannotConsumeDeferredClaims() external {
        eth.impair(104);
        eth.refund(true);
        eth.refund(false);
        eth.refund(false);
        require(ALICE.balance == 1_000_000 - 310 + 5 && escrow.owed() == 199);
        eth.collect(false, false);
        require(escrow.reserved() == 101);
        eth.collect(true, true);
        eth.collect(false, true);
        eth.collect(false, true);
        eth.checkClaims();
        eth.checkRefund();
        require(escrow.reserved() == 0 && ESCROW.balance == 100);
        afterInvariant();
    }

    function testNoticeAndExpiryApplyToTheSameFixedList() external {
        eth.advance(2, 59);
        eth.release(3, 0, 0);
        require(!register.consumed(ESCROW, 3));
        eth.advance(0, 1);
        eth.release(3, 0, 0);
        eth.advance(2, 3540);
        eth.release(7, 0, 0);
        require(register.consumed(ESCROW, 3) && !register.consumed(ESCROW, 7));
        afterInvariant();
    }

    function afterInvariant() public override {
        eth.collect(false, true);
        eth.collect(true, true);
        eth.checkClaims();
        eth.checkRefund();
        require(escrow.reserved() == 0);
        super.afterInvariant();
    }
}

contract TokenEscrowModelTest is EscrowModel {
    TokenEscrowBook private tokens;

    function setUp() external {
        vm.etch(TOKEN, address(new EscrowPermitToken()).code);
        prepare(TOKEN);
        escrow.activate(admission(".token"));
        tokens = new TokenEscrowBook(escrow, vm.addr(0xA11CE));
        book = tokens;
        outbox[book.root()] = book.root();
        vm.roll(100);
        // The same entry must succeed after an inexact transfer fails. Exhaust
        // the bucket, refill one unit and retry on the first eligible second.
        tokens.fund(1000, 0, true, 1);
        tokens.checkPermit();
        tokens.fund(1000, 0, false, 0);
        tokens.release(0, 0, 2);
        require(!register.consumed(ESCROW, 0) && escrow.owed() == 1000);
        tokens.release(0, 0, 0);
        require(register.consumed(ESCROW, 0) && escrow.owed() == 0);
        tokens.advance(4, 431);
        tokens.fund(1000, 3, true, 0);
        tokens.release(2, 0, 0);
        require(!register.consumed(ESCROW, 2));
        tokens.advance(0, 1);
        tokens.release(2, 0, 0);
        require(register.consumed(ESCROW, 2) && escrow.owed() == 999);
    }

    function invariant_NominalDepositsEqualOwedPlusReleases() external view {
        book.checkLedger();
    }

    function invariant_OnlyTheBoundRecipientReceivesValue() external view {
        book.checkRecipients();
    }

    function invariant_DepositSequenceDeadlineAndCooldown() external view {
        book.checkDeposits();
    }

    function invariant_ConsumptionAndPacingCommitWithPayment() external view {
        book.checkRegister();
    }

    function invariant_PermitAndTransferRollBackTogether() external view {
        tokens.checkPermit();
    }

    function testInlineAndPreminedPermitRollbackAtExpiryAndTransferFailure() external {
        tokens.advance(4, 1);
        tokens.fund(1, 1, false, 0);
        tokens.fund(1, 2, true, 0);
        tokens.checkPermit();
        tokens.fund(1, 0, false, 2);
        tokens.checkPermit();
        require(escrow.sequence() == 2);
        tokens.fund(1, 3, true, 0);
        tokens.checkPermit();
        require(escrow.sequence() == 3);
        afterInvariant();
    }
}
