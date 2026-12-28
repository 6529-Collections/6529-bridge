// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeFfg as F} from "./NativeFfg.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {CheckpointVm} from "../CheckpointFixture.sol";

contract NativeFfgTest {
    CheckpointVm private constant vm = CheckpointVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function point(uint64 e) private pure returns (F.Point memory) {
        return F.Point(e, keccak256(abi.encode(e)));
    }

    function expectPoint(F.Point memory p, uint64 e) private pure {
        require(p.epoch == e && p.root == point(e).root, "checkpoint");
    }

    function full() private pure returns (F.Weights memory) {
        return F.Weights(1200, 1200, 0, true);
    }

    // Native ffg.rs test vectors for strict equality on both denominators.
    function testFirstDayWeightAndStrictThreshold() public pure {
        F.Weights memory day = F.Weights(1200, 0, 600, true);
        require(!F.justified(200, day) && F.justified(201, day));
        day.f = 0;
        require(!F.justified(400, day) && F.justified(401, day));
        day.f = 600;
        day.x = 450;
        require(!F.justified(300, day) && F.justified(301, day));
        day = full();
        require(!F.justified(800, day) && F.justified(801, day));
        uint64 max = type(uint64).max;
        day = F.Weights(max, max, 0, true);
        uint64 limit = max / 3 * 2;
        require(!F.justified(limit, day) && F.justified(limit + 1, day));
    }

    function testFuzzMinimumWinningWeight(uint64 w, uint64 x, uint64 first) public pure {
        if (first > w) first = w;
        F.Weights memory day = F.Weights(w, x, first, true);
        uint64 floor = (w - first) / 3;
        uint64 active = uint64(uint256(x) * 2 / 3);
        uint64 limit = active > floor ? active : floor;
        require(!F.justified(limit, day) && F.justified(limit + 1, day));
    }

    function testMissingRosterIsDifferentFromPresentEmptyRoster() public pure {
        F.State memory s;
        s.currentWeight = 1;
        F.Weights memory day;
        F.State memory n = F.step(s, 6, point(5).root, point(6).root, day, day);
        require(n.bits == 0 && n.current.root == 0);
        day.present = true;
        n = F.step(s, 6, point(5).root, point(6).root, day, day);
        require(n.bits == 1);
        expectPoint(n.current, 6);
    }

    function testEarlyEpochsRotateWeightsOnly() public pure {
        F.State memory s;
        s.bits = 1;
        s.currentWeight = 801;
        s.previousWeight = 1000;
        F.State memory n = F.step(s, 0, 0, point(0).root, full(), full());
        require(n.bits == 1 && n.previousWeight == 801 && n.currentWeight == 0);
        n = F.step(n, 1, point(0).root, point(1).root, full(), full());
        require(n.bits == 1 && n.previousWeight == 0 && n.currentWeight == 0);
        require(n.current.root == 0 && n.previous.root == 0 && n.finalized.root == 0);
    }

    function checkMask(uint64 p, uint64 c, uint8 bits, uint64 weight, uint64 winner) private pure {
        F.State memory s;
        s.previous = point(p);
        s.current = point(c);
        s.finalized = point(2);
        s.bits = bits;
        s.currentWeight = weight;
        F.State memory n = F.step(s, 9, point(8).root, point(9).root, full(), full());
        expectPoint(n.finalized, winner);
        expectPoint(n.previous, c);
        require(n.previousWeight == weight && n.currentWeight == 0);
    }

    function testFourMasksUseOldCheckpointsInNativeOrder() public pure {
        checkMask(6, 8, 7, 0, 6); // 1110
        checkMask(7, 8, 3, 0, 7); // 0110
        checkMask(5, 7, 3, 801, 7); // 0111
        checkMask(5, 8, 1, 801, 8); // 0011
        checkMask(6, 7, 7, 801, 7); // 1 and 3
        checkMask(7, 8, 3, 801, 8); // 2 and 4
        checkMask(6, 7, 3, 800, 2); // mask 6 but wrong epoch
        checkMask(7, 8, 8, 801, 2); // high bit discarded
    }

    function testBoundaryUsesEachTargetDayAndCurrentTakesPrecedence() public pure {
        F.State memory s;
        s.previous = point(6);
        s.current = point(7);
        s.previousWeight = 500;
        s.currentWeight = 500;
        F.Weights memory quiet = F.Weights(1200, 300, 0, true);
        F.State memory n = F.step(s, 9, point(8).root, point(9).root, quiet, full());
        expectPoint(n.current, 8);
        require(n.bits == 2);
        n = F.step(s, 9, point(8).root, point(9).root, full(), quiet);
        expectPoint(n.current, 9);
        require(n.bits == 1);
        n = F.step(s, 9, point(8).root, point(9).root, quiet, quiet);
        expectPoint(n.current, 9);
        require(n.bits == 3);
    }

    function testCopyAndUnrealizedStepNeverAlias() public pure {
        F.State memory s;
        s.bits = 1;
        s.current = point(5);
        s.previous = point(4);
        s.finalized = point(3);
        s.currentWeight = 801;
        s.oldestEpoch = 4;
        bytes32 before = keccak256(F.encode(s));
        F.State memory n = F.step(s, 6, point(5).root, point(6).root, full(), full());
        expectPoint(n.current, 6);
        expectPoint(n.finalized, 5);
        require(n.oldestEpoch == 4);
        n.previous.root = 0;
        expectPoint(n.finalized, 5);
        n.finalized.epoch = 7;
        n.current.epoch = 8;
        F.State memory duplicate = F.copy(s);
        duplicate.previous.root = 0;
        duplicate.current.epoch = 1;
        duplicate.finalized.root = 0;
        require(keccak256(F.encode(s)) == before);
    }

    function testSourceAndEpochMustBothMatch() public pure {
        F.State memory s;
        s.previous = point(5);
        s.current = point(6);
        require(!F.count(s, 8, 8, s.previous, 500));
        require(!F.count(s, 8, 7, s.current, 500));
        require(!F.count(s, 8, 8, F.Point(6, point(5).root), 500));
        require(!F.count(s, 8, 7, F.Point(6, point(5).root), 500));
        require(!F.count(s, 8, 6, s.previous, 500));
        require(!F.count(s, 8, 9, s.current, 500));
        require(!F.count(s, 0, type(uint64).max, s.previous, 500));
        require(F.count(s, 8, 8, s.current, 27));
        require(F.count(s, 8, 7, s.previous, 34));
        require(F.count(s, 8, 8, s.current, 1));
        require(s.currentWeight == 28 && s.previousWeight == 34);
    }

    function overflow() external pure {
        F.State memory s;
        s.currentWeight = type(uint64).max;
        F.count(s, 8, 8, s.current, 1);
    }

    function testWeightCannotWrap() public view {
        try this.overflow() {
            revert("accepted overflow");
        } catch Panic(uint256 code) {
            require(code == 0x11);
        }
    }

    function testRetentionWindowChangesCannotMoveFloorBack() public pure {
        F.State memory s;
        require(F.retentionFloor(0, 2, 4) == 0);
        require(F.retentionFloor(12, 1, 0) == 11);
        require(F.retentionFloor(12, 4, 0) == 9);
        require(F.retentionFloor(12, 2, 4) == 5);
        F.retain(s, F.retentionFloor(7, 2, 0));
        require(s.oldestEpoch == 6);
        F.retain(s, F.retentionFloor(8, 2, 4));
        require(s.oldestEpoch == 6);
        F.retain(s, F.retentionFloor(14, 2, 4));
        require(s.oldestEpoch == 7);
    }

    function testFuzzRangesMatchSlotScan(uint48 parent, uint8 gap, uint8 keep) public pure {
        uint64 slot = uint64(parent) + gap + 1;
        uint64 floor = slot / 8 > keep ? slot / 8 - keep : 0;
        F.Ranges memory r = F.slotEpochs(parent, slot, floor);
        uint64 written = r.firstWritten;
        uint64 processed = r.firstProcessed;
        for (uint64 x = parent; x <= slot; ++x) {
            if (x % 8 != 0) continue;
            if (x < slot && x / 8 >= floor) require(written++ == x / 8);
            if (x > parent) require(processed++ == x / 8);
        }
        require(written == r.endWritten && processed == r.endProcessed);
    }

    function testSkippedEpochsRotateWeightsAndUseParentCheckpoint() public pure {
        // Last block at slot 48 (epoch 6). The next block at slot 73
        // writes checkpoints 6..9, and enters epochs 7, 8 and 9 in turn.
        F.Ranges memory r = F.slotEpochs(48, 73, F.retentionFloor(9, 2, 4));
        require(r.firstWritten == 6 && r.endWritten == 10);
        require(r.firstProcessed == 7 && r.endProcessed == 10);
        F.State memory s;
        s.bits = 1;
        s.current = point(5);
        s.previous = point(4);
        s.finalized = point(3);
        s.currentWeight = 801;
        bytes32 parent = point(6).root;
        for (uint64 c = r.firstProcessed; c < r.endProcessed; ++c) {
            s = F.step(s, c - 1, c == 7 ? point(5).root : parent, parent, full(), full());
            F.retain(s, F.retentionFloor(c, 2, 4));
        }
        expectPoint(s.current, 6);
        expectPoint(s.previous, 6);
        expectPoint(s.finalized, 5);
        require(s.bits == 12 && s.previousWeight == 0 && s.currentWeight == 0 && s.oldestEpoch == 2);
        // Vote for the previous epoch is eligible under its own source.
        require(F.count(s, 9, 8, point(6), 801));
        s = F.step(s, 9, parent, parent, full(), full());
        require(s.current.epoch == 8 && s.current.root == parent);
        expectPoint(s.finalized, 5);
    }

    function testMissedDayBoundaryUsesPriorRosterForLateVote() public pure {
        // Eight slots per epoch, 30 seconds per slot, midnight anchor.
        // Slot 2880 is empty. Slot 2881 writes the previous block root
        // as epoch 360's checkpoint before counting either target.
        F.Ranges memory r = F.slotEpochs(2878, 2881, 353);
        require(r.firstWritten == 360 && r.endWritten == 361);
        require(r.firstProcessed == 360 && r.endProcessed == 361);
        F.State memory s;
        s.previous = point(357);
        s.current = point(358);
        s.bits = 1;
        s.currentWeight = 550;
        F.Weights memory oldDay = F.Weights(1200, 900, 0, true);
        F.Weights memory newDay = F.Weights(1200, 600, 0, true);
        s = F.step(s, 359, point(358).root, point(359).root, oldDay, oldDay);
        require(s.previousWeight == 550 && s.bits == 2);
        require(F.count(s, 360, 359, point(358), 50));
        require(F.count(s, 360, 360, point(358), 550));
        bytes32 parent = keccak256("block at 2878");
        s = F.step(s, 360, point(359).root, parent, oldDay, newDay);
        // Prior day's 600 is exactly on its threshold. Only 360 justifies.
        require(s.bits == 5 && s.current.epoch == 360 && s.current.root == parent);
        expectPoint(s.previous, 358);
        require(s.finalized.root == 0);
    }

    function testBoundaryAndLongGapUseDifferentWriteAndProcessingRanges() public pure {
        F.Ranges memory r = F.slotEpochs(47, 48, 0);
        require(r.firstWritten == r.endWritten && r.firstProcessed == 6 && r.endProcessed == 7);
        r = F.slotEpochs(48, 49, 0);
        require(r.firstWritten == 6 && r.endWritten == 7 && r.firstProcessed == r.endProcessed);
        r = F.slotEpochs(49, 800, 93);
        require(r.firstWritten == 93 && r.endWritten == 100 && r.firstProcessed == 7 && r.endProcessed == 101);
        r = F.slotEpochs(type(uint64).max - 8, type(uint64).max, 0);
        require(r.endWritten == r.firstWritten + 1 && r.endProcessed == r.firstProcessed + 1);
    }

    function assertOpening(bytes32 root, bytes calldata proof, bytes calldata record) external pure {
        require(record.length == 149 && keccak256(StateProof.verify(root, hex"0c1a", proof)) == keccak256(record));
    }

    // The two-slot checked history exercises the same record encoding and
    // epoch transition. Only this test uses its clock and pinned block roots.
    function testFinalityRecordAgainstTwoValidatorOpenings() public view {
        string memory history = vm.readFile("fixtures/r19/checked-schedule/history.json");
        F.State memory s;
        s.bits = 14;
        s.previous = F.Point(224, vm.parseJsonBytes32(history, ".blocks[16].root"));
        s.current = F.Point(225, vm.parseJsonBytes32(history, ".blocks[18].root"));
        s.finalized = F.Point(223, vm.parseJsonBytes32(history, ".blocks[14].root"));
        s.previousWeight = 540000;
        s.currentWeight = 270000;
        s.oldestEpoch = 220;
        F.Weights memory day = F.Weights(540000, 540000, 0, true);
        bytes32 at226 = vm.parseJsonBytes32(history, ".blocks[20].root");
        bytes32 at227 = vm.parseJsonBytes32(history, ".blocks[22].root");
        bytes32 at228 = 0xfda5c34af0488a127c997afe96a2363702adfdc98ee21b134287b7d98959a24e;
        bytes32 at229 = 0xcc09ba1c4dad082ab1b0486230df9c5b551443e4c458f4ab4983ea3bbe1fde99;
        s = F.step(s, 227, at226, at227, day, day);
        F.retain(s, F.retentionFloor(228, 2, 4));
        require(F.count(s, 228, 227, s.previous, 270000));
        this.assertOpening(at228, vm.parseJsonBytes(history, ".blocks[24].proofs.finality"), F.encode(s));
        require(F.count(s, 228, 228, s.current, 270000));
        s = F.step(s, 228, at227, at228, day, day);
        F.retain(s, F.retentionFloor(229, 2, 4));
        require(F.count(s, 229, 228, s.previous, 270000));
        this.assertOpening(at229, vm.parseJsonBytes(history, ".blocks[26].proofs.finality"), F.encode(s));
    }
}
