// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox as List} from "../../src/Outbox.sol";
import {Outbox} from "../../src/r19/Outbox.sol";
import {BridgeAdmissions} from "../../src/r19/BridgeAdmissions.sol";
import {ConsumptionRegister, IOutboxAdmissions} from "../../src/r19/ConsumptionRegister.sol";
import {ICheckpoints} from "../../src/r19/ICheckpoints.sol";
import {AssetFixture, HistoryAssetVm} from "./AssetFixture.sol";
import {InvariantTargets} from "../InvariantTargets.sol";

/// Register-only receiver. The register leaves CALL/VOID sequencing and
/// payload execution to the application. A revert undoes both writes here.
contract MessageLine {
    uint256 public executions;
    error Bounced();

    function deliver(Outbox.Entry calldata e, Outbox.Proof calldata p, bytes calldata data, bool bounce)
        external
        returns (bytes32 id)
    {
        id = ConsumptionRegister(e.register).consume(e, p, keccak256(data), msg.sender);
        executions++;
        if (bounce) revert Bounced();
    }
}

contract MessagePins is ICheckpoints {
    struct Pin {
        bytes32 top;
        uint64 count;
        uint64 accepted;
    }

    address private immutable book;
    bytes32 private immutable network;
    bytes32 private tip;
    mapping(bytes32 => Pin) private pins;

    constructor(bytes32 net, bytes32 h2) {
        book = msg.sender;
        network = net;
        tip = h2;
        pins[h2] = Pin(0, 0, uint64(block.timestamp));
    }

    function pin(bytes32 root, bytes32 top, uint64 count) external {
        require(msg.sender == book && pins[root].accepted == 0);
        pins[root] = Pin(top, count, uint64(block.timestamp));
        tip = root;
    }

    function rootAt(bytes32 root) external view returns (bytes32) {
        return pins[root].top;
    }

    function checkpoint(bytes32 root) external view returns (bytes32, bytes32, uint64, uint64, uint64) {
        Pin memory selected = pins[root];
        require(selected.accepted != 0, "unrecognized checkpoint");
        return (network, selected.top, 2 + selected.count, selected.accepted, selected.accepted);
    }

    function latest(bytes32 requested) external view returns (bytes32) {
        require(requested == network);
        return tip;
    }
}

/// Admission uses the real four state openings per line from height two.
/// The checkpoint source here stipulates that root and a separate growing
/// mixed outbox. It establishes neither finality nor deployed code identity.
contract MessageBook is AssetFixture {
    MessagePins private source;
    address[4] private lines;
    bytes32[4] private issuers;
    bool[4] private active;
    BridgeAdmissions.Proof[2] private records;
    ConsumptionRegister private unrestricted;
    bytes32 private network;

    mapping(uint64 => bytes32) private blocks;
    mapping(uint64 => Outbox.Entry) private entries;
    bytes32[] private leaves;
    uint64 private size;

    // All expectations advance from inputs, including the outcome of a
    // callback, without reading register storage or trusting return values.
    uint256[2] private ready;
    uint256[4] private delivered;
    mapping(uint64 => bool) private done;
    uint256 public retries;
    uint256 public timingErrors;
    uint256 public openingErrors;
    uint256 public rollbackErrors;
    bytes32 public expectedEvents;
    bytes32 public observedEvents;

    constructor() {
        vm.roll(100);
        vm.warp(1_800_000_000);
        string memory json = vm.readFile("fixtures/r19/finality/assets.json");
        network = vm.parseJsonBytes32(json, ".networkId");
        bytes32 h2 = vm.parseJsonBytes32(json, ".h2.root");
        source = new MessagePins(network, h2);
        records[0] = admission(json, ".h2.gateway", h2);
        records[1] = admission(json, ".h2.escrow", h2);
        issuers[2] = vm.parseJsonBytes32(json, ".h2.gateway.lineId");
        issuers[3] = vm.parseJsonBytes32(json, ".h2.escrow.lineId");
        admissions = new BridgeAdmissions(source, network);
        vm.etch(address(closed), address(new ConsumptionRegister(source, network, admissions)).code);
        unrestricted = new ConsumptionRegister(source, network, IOutboxAdmissions(address(0)));
        lines = [address(new MessageLine()), address(new MessageLine()), address(gateway), address(escrow)];
        vm.etch(lines[2], lines[0].code);
        vm.etch(lines[3], lines[0].code);
        active[0] = true;
        active[1] = true;
        for (uint8 i; i < 4; ++i) {
            _append(i, 0, 0, 40);
        }
    }

    function enroll(bool second, bool swapped) external {
        uint8 key = second ? 1 : 0;
        uint8 lane = key + 2;
        BridgeAdmissions.Proof memory p = records[swapped ? 1 - key : key];
        vm.prank(lines[lane]);
        (bool ok,) = address(admissions).call(abi.encodeCall(admissions.admit, (address(closed), issuers[lane], p)));
        require(ok == (!swapped && !active[lane]), "admission decision");
        if (!swapped) active[lane] = true;
    }

    function advance(uint8 secondsLater, uint8 blocksLater) external {
        vm.warp(block.timestamp + secondsLater % 11);
        vm.roll(block.number + blocksLater % 6);
    }

    function append(uint8 lane, uint8 start, uint8 notice, uint8 life) external {
        _append(lane % 4, start % 7, notice % 8, 1 + life % 60);
    }

    function _append(uint8 lane, uint8 start, uint8 notice, uint8 life) private {
        Outbox.Entry storage e = entries[size];
        e.index = size;
        e.line = lines[lane];
        e.kind = lane + 1;
        e.issuerKind = 3;
        e.issuer = issuers[lane];
        e.seq = lane < 2 ? size : 0;
        e.origin = keccak256(abi.encode("origin", size));
        e.register = lane < 2 ? address(unrestricted) : address(closed);
        e.dataHash = keccak256(abi.encode(size, lane));
        e.notBefore = uint64(block.timestamp) + start;
        e.noticeSec = notice;
        e.expiresAt = uint64(block.timestamp) + life;
        bytes32 tag = keccak256("6529.OutboxEntry.v1");
        leaves.push(keccak256(abi.encode(tag, network, uint64(31337), e)));
        ++size;
        bytes32 top = List.fold(leaves);
        blocks[size] = keccak256(abi.encode("prefix", size, top));
        source.pin(blocks[size], top, size);
    }

    // Split at the largest power of two strictly below the current
    // length. Each right fringe is a smaller tree with no padding.
    function _tree(uint64 first, uint64 length, uint64 index, bytes32[] memory path)
        private
        view
        returns (bytes32 top, uint256 depth)
    {
        if (length == 1) return (leaves[first], 0);
        uint64 split = 1;
        while (split * 2 < length) split *= 2;
        (bytes32 left, uint256 a) = _tree(first, split, index, path);
        (bytes32 right, uint256 b) = _tree(first + split, length - split, index, path);
        if (index >= first && index < first + length) {
            depth = a + b;
            path[depth++] = index < first + split ? right : left;
        }
        top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), left, right));
    }

    function _proof(uint64 i, uint64 count) private view returns (Outbox.Proof memory p) {
        p.blockRoot = blocks[count];
        p.count = count;
        bytes32[] memory scratch = new bytes32[](64);
        (bytes32 top, uint256 depth) = _tree(0, count, i, scratch);
        require(keccak256(abi.encode(keccak256("6529.OutboxRoot.v2"), count, top)) == source.rootAt(p.blockRoot));
        p.siblings = new bytes32[](depth);
        for (uint256 j; j < depth; ++j) {
            p.siblings[j] = scratch[j];
        }
    }

    function relay(uint16 chosen, uint16 offset, uint8 operator) external {
        uint64 i = chosen % size;
        _attempt(i, i + 1 + offset % (size - i), operator, 0);
    }

    function mismatch(uint16 chosen, uint8 fault) external {
        _attempt(chosen % size, size, 0, 1 + fault % 4);
    }

    function retry(uint16 chosen, uint8 operator) external {
        uint64 i = chosen % size;
        _attempt(i, i + 1, operator, 5);
        _attempt(i, i + 1, operator ^ 1, 0);
    }

    function _expected(Outbox.Entry memory e, uint8 lane, uint64 count, uint8 fault) private view returns (bytes4) {
        if (fault == 1) return ConsumptionRegister.InvalidEntry.selector;
        if (done[e.index]) return ConsumptionRegister.AlreadyConsumed.selector;
        if (!active[lane]) return ConsumptionRegister.NotAdmitted.selector;
        if (fault == 2 || fault == 3) return ConsumptionRegister.InvalidProof.selector;
        if (fault == 4) return Outbox.InvalidCount.selector;
        (,,,, uint64 accepted) = source.checkpoint(blocks[count]);
        uint256 start = accepted + e.noticeSec;
        if (e.notBefore > start) start = e.notBefore;
        if (block.timestamp < start || block.timestamp >= e.expiresAt) return ConsumptionRegister.InvalidTime.selector;
        if (block.number < ready[lane / 2]) return ConsumptionRegister.TooSoon.selector;
        if (fault == 5) return MessageLine.Bounced.selector;
        return 0;
    }

    function _attempt(uint64 i, uint64 count, uint8 operator, uint8 fault) private {
        Outbox.Entry memory e = entries[i];
        uint8 lane = uint8(e.kind - 1);
        bytes4 expected = _expected(e, lane, count, fault);
        Outbox.Proof memory p = _proof(i, count);
        bytes memory payload = abi.encode(i, lane);
        if (fault == 1) payload = hex"00";
        if (fault == 2) e.origin ^= bytes32(uint256(1));
        if (fault == 3) p.blockRoot = blocks[count - 1];
        if (fault == 4) p.count = uint64(type(uint32).max) + 1;
        address relayer = address(uint160(0xA000 + uint256(operator)));
        vm.recordLogs();
        vm.prank(relayer);
        (bool ok, bytes memory result) = e.line.call(abi.encodeCall(MessageLine.deliver, (e, p, payload, fault == 5)));
        HistoryAssetVm.Log[] memory logs = vm.getRecordedLogs();
        if (expected == ConsumptionRegister.InvalidTime.selector && (ok || bytes4(result) != expected)) {
            timingErrors++;
        } else if (fault >= 1 && fault <= 4 && (ok || bytes4(result) != expected)) {
            openingErrors++;
        } else if (expected == MessageLine.Bounced.selector) {
            if (
                ok || bytes4(result) != expected || ConsumptionRegister(e.register).consumed(e.line, i)
                    || ConsumptionRegister(e.register).nextBlock() != ready[lane / 2]
                    || MessageLine(e.line).executions() != delivered[lane]
            ) rollbackErrors++;
            retries++;
        } else if (expected != 0) {
            require(!ok && bytes4(result) == expected, "unexpected rejection");
        } else {
            require(ok, "valid delivery refused");
            done[i] = true;
            delivered[lane]++;
            ready[lane / 2] = block.number + (lane < 2 ? 4 : 2);
            expectedEvents = keccak256(abi.encode(expectedEvents, e.register, e.line, i, leaves[i], relayer));
            require(logs.length == 1 && logs[0].topics.length == 1, "one register event");
            require(logs[0].topics[0] == keccak256("Consumed(address,uint64,bytes32,address)"));
            require(result.length == 32 && bytes32(result) == leaves[i], "wrong entry id");
            observedEvents =
                keccak256(abi.encodePacked(observedEvents, bytes32(uint256(uint160(logs[0].emitter))), logs[0].data));
        }
    }

    function checkBinding() external view {
        for (uint8 lane = 2; lane < 4; ++lane) {
            address line = lines[lane];
            bytes32 issuer = issuers[lane];
            uint16 kind = lane + 1;
            require(admissions.admitted(address(closed), line, issuer, kind) == active[lane]);
            require(!admissions.admitted(address(unrestricted), line, issuer, kind));
            require(!admissions.admitted(address(closed), line, issuers[lane ^ 1], kind));
            require(!admissions.admitted(address(closed), line, issuer, (lane ^ 1) + 1));
        }
    }

    function checkConsumption() external view {
        for (uint64 i; i < size; ++i) {
            Outbox.Entry storage e = entries[i];
            require(ConsumptionRegister(e.register).consumed(e.line, i) == done[i], "consumption bit");
        }
        for (uint8 lane; lane < 4; ++lane) {
            require(MessageLine(lines[lane]).executions() == delivered[lane]);
        }
    }

    function checkPacing() external view {
        require(unrestricted.nextBlock() == ready[0] && closed.nextBlock() == ready[1]);
    }
}

contract MessageModelTest is InvariantTargets {
    MessageBook private book;

    function setUp() external {
        book = new MessageBook();
    }

    function targetContracts() external view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = address(book);
    }

    function invariant_AdmissionBindsRegisterIssuerAndKind() external view {
        book.checkBinding();
    }

    function invariant_ConsumedExactlyOnceAcrossPrefixes() external view {
        book.checkConsumption();
    }

    function invariant_RegisterPacingIsIndependent() external view {
        book.checkPacing();
    }

    function invariant_NoticeAndExpiryUseSelectedCheckpoint() external view {
        require(book.timingErrors() == 0);
    }

    function invariant_FailedExecutionLeavesRetryAvailable() external view {
        require(book.rollbackErrors() == 0);
    }

    function invariant_DeliveryBindsEntryAndRelayer() external view {
        require(book.expectedEvents() == book.observedEvents());
    }

    function invariant_OnlyMatchingListOpeningsDeliver() external view {
        require(book.openingErrors() == 0);
    }

    function testInterleavedAdmissionNoticeRetryAndReplay() external {
        book.relay(2, 0, 0);
        book.enroll(false, true);
        book.enroll(false, false);
        book.enroll(true, false);
        book.enroll(true, true);
        book.retry(2, 0);
        book.retry(0, 1);
        book.relay(3, 0, 0);
        book.relay(1, 0, 0);
        book.advance(0, 2);
        book.relay(3, 0, 0);
        book.append(0, 2, 5, 10);
        book.advance(4, 2);
        book.append(1, 0, 0, 0); // The minimum lifetime is one second.
        book.advance(1, 0);
        book.relay(4, 1, 0); // The later root is still in its notice period.
        book.relay(5, 0, 0); // Exclusive expiry.
        book.retry(4, 2);
        book.relay(4, 1, 1);
        book.advance(4, 4);
        for (uint8 i; i < 4; ++i) {
            book.mismatch(1, i);
        }
        book.relay(1, 0, 0);
        require(book.retries() == 3);
        require(book.expectedEvents() != 0 && book.expectedEvents() == book.observedEvents());
        require(book.openingErrors() + book.timingErrors() + book.rollbackErrors() == 0);
        book.checkBinding();
        book.checkPacing();
        book.checkConsumption();
    }
}
