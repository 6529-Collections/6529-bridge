// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {R20Roster as Old} from "./r19/native/OldRoster.sol";
import {R20Roster as New, DataPage} from "./r19/native/R20Roster.sol";

interface Vm {
    function readFileBinary(string calldata) external view returns (bytes memory);
    function expectRevert(bytes4) external;
    function toString(uint256) external pure returns (string memory);
}

abstract contract Pick {
    using Old for Old.Day;
    using New for New.Day;

    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    uint256 immutable n;
    bytes32 constant network = bytes32(uint256(29));
    bytes32 constant seed = bytes32(uint256(654));
    Old.Book oldBook;
    New.Book newBook;
    Old.Day oldDay;
    New.Day newDay;
    New.Day spare;
    bytes rawRows;
    bytes32 expected;
    bytes32 pairs;

    constructor(uint256 count) {
        n = count;
    }

    function setUp() external {
        this.init(vm.readFileBinary(string.concat("fixtures/", vm.toString(n))));
    }

    function init(bytes calldata fixture) external {
        // Deterministic pre-existing identity pages isolate the list-root,
        // authenticated-row and selection paths from enrollment and signatures.
        uint256 start = 32 + 11 * n;
        bytes memory book = abi.encodePacked(bytes1(0), uint16(n));
        for (uint256 i; i < n; i += 32) {
            uint256 end = i + 32 < n ? i + 32 : n;
            address page = address(new DataPage(bytes.concat(hex"00", fixture[start + 160 * i:start + 160 * end])));
            book = bytes.concat(book, bytes20(page));
        }
        bytes memory ordered = bytes.concat(book, fixture[32 + 9 * n:start]);
        address directory = address(new DataPage(ordered));
        pairs = keccak256(ordered);
        expected = bytes32(fixture[:32]);
        oldBook.directories[pairs] = directory;
        newBook.directories[pairs] = directory;
        bytes calldata rows = fixture[32:32 + 9 * n];
        rawRows = rows;
        oldDay.install(20746, expected, pairs, rows, oldBook);
        newDay.install(20746, expected, pairs, rows, newBook);
        require(oldDay.root == newDay.root && oldDay.w == newDay.w && oldDay.x == newDay.x && oldDay.f == newDay.f);
    }

    function open(bytes calldata rows) external {
        oldDay.prepare(rows);
        newDay.prepare(rows);
    }

    function openNew(bytes calldata rows) external {
        newDay.prepare(rows);
    }

    function installNew(bytes calldata rows) external {
        spare.install(20746, expected, pairs, rows, newBook);
    }

    function testRowCommitment() external {
        bytes memory bad = rawRows;
        bad[8] = bytes1(uint8(2));
        vm.expectRevert(New.WrongRoster.selector);
        this.installNew(bad);
        vm.expectRevert(New.WrongRoster.selector);
        this.openNew(bad);
        vm.expectRevert(New.WrongRoster.selector);
        this.openNew(hex"0001");
        this.open(rawRows);
        require(keccak256(oldDay.loadRows()) == keccak256(newDay.loadRows()));
    }

    function _mask(uint256 step) internal view returns (uint256[4] memory mask) {
        for (uint256 i; i < n; i += step) {
            mask[i >> 8] |= uint256(1) << (i & 255);
        }
    }

    function _check(uint256[4] memory mask) internal view returns (uint64 w) {
        bytes memory rows = oldDay.loadRows();
        uint64 active;
        uint256 k;
        for (uint256 i; i < n; ++i) {
            if (!Old.has(mask, i)) continue;
            ++k;
            w += Old.weightAt(rows, i);
            active += Old.activeAt(rows, i);
        }
        require(New.covers(mask, n) == (k == n));
        require(New.sum(rows, mask, false) == w && New.sum(rows, mask, true) == active);
        if (k == n) require(w == newDay.w && active == newDay.x);
    }

    function testEveryMaskWord() external {
        this.open(rawRows);
        uint256[4] memory mask;
        _check(mask);
        mask = _mask(1);
        _check(mask);
        for (uint256 i; i < n; i += 256) {
            mask[i >> 8] ^= 1;
            _check(mask);
        }
        _check(_mask(2));
        _check(_mask(17));
    }

    function testBoundaries() external {
        this.open(rawRows);
        for (uint256 step = 1; step <= 3; ++step) {
            uint256[4] memory mask = _mask(step);
            uint64 total = _check(mask);
            for (uint256 k; k < 2; ++k) {
                bool accountOrder = k == 1;
                for (uint256 j; j < 4; ++j) {
                    uint256 x = j == 0 ? 0 : j == 1 ? total - 1 : j == 2 ? total / 2 : uint256(1) << 48;
                    if (x >= total) continue;
                    require(oldDay.pick(mask, x, accountOrder) == newDay.pick(mask, x, accountOrder));
                }
            }
        }
    }

    function _draw(uint64 slot, uint32 version, uint64 floor, uint256 step, bool backup) internal view {
        uint64 epoch = slot / 8;
        uint256[4] memory original = _mask(step);
        uint64 total = _check(original);
        uint256[4] memory eligible = _mask(step);
        uint64 weight = total;
        if (version < 3 || epoch < 7 || epoch - 7 < floor) {
            delete eligible;
            weight = 0;
        }
        bool ordered = version >= 3 && epoch % 4 == 0 && slot % 8 == (version == 3 ? 0 : 1);
        uint256 index;
        if (ordered) {
            bytes32 offset = keccak256(abi.encode(keccak256("6529.ChainRosterSlot.v1"), network));
            uint64 x = uint64(uint256(epoch / 4) * 0x9e3779b97f4a7c15 + uint64(bytes8(offset)));
            index = oldDay.pick(_mask(1), uint256(oldDay.w) * x >> 64, true);
        } else {
            uint256 h = uint256(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, slot, seed)));
            index = weight > oldDay.w / 2
                ? oldDay.pick(eligible, h % weight, false)
                : oldDay.pick(_mask(1), h % oldDay.w, false);
        }
        if (backup) {
            if (weight == 0) {
                eligible = _mask(1);
                weight = oldDay.w;
            }
            bytes32 account = oldDay.accountAt(index);
            bytes memory rows = oldDay.loadRows();
            for (uint256 i; i < n; ++i) {
                if (Old.has(eligible, i) && oldDay.accountAt(i) == account) {
                    eligible[i >> 8] &= ~(uint256(1) << (i & 255));
                    weight -= Old.weightAt(rows, i);
                }
            }
            uint256 b = uint256(keccak256(abi.encode(keccak256("6529.ChainBackupProposer.v1"), network, slot, seed)));
            index = oldDay.pick(eligible, b % weight, false);
            require(oldDay.accountAt(index) != account);
        }
        bytes32 id = oldDay.idAt(index);
        require(oldDay.proposer(oldDay, network, slot, seed, id, original, total, version, floor) == backup);
        uint256 chosen = newDay.proposer(newDay, network, slot, seed, id, _mask(step), total, version, floor);
        require(index == chosen && keccak256(oldDay.keyOf(id)) == keccak256(newDay.keyAt(chosen)));
    }

    function testPrimary() external {
        this.open(rawRows);
        _draw(8, 1, 0, 1, false);
        _draw(64, 3, 0, 1, false);
        _draw(6081, 20, 0, 1, false);
        _draw(6082, 20, 0, 1, false);
        _draw(6083, 20, 0, 2, false);
        _draw(6084, 20, 0, 9, false);
        _draw(6085, 20, 754, 3, false);
    }

    function testBackup() external {
        this.open(rawRows);
        _draw(6081, 20, 0, 1, true);
        _draw(6082, 20, 0, 2, true);
        _draw(6083, 20, 0, 9, true);
        _draw(6084, 20, 754, 3, true);
    }

    function invalid(bool baseline, uint64 slot, uint32 version) external view {
        uint256[4] memory mask = _mask(1);
        if (baseline) oldDay.proposer(oldDay, network, slot, seed, 0, mask, oldDay.w, version, 0);
        else newDay.proposer(newDay, network, slot, seed, 0, mask, newDay.w, version, 0);
    }

    function emptyVote(bool baseline, bool nonempty, uint256 backup) external view {
        uint256[4] memory mask;
        if (nonempty) mask[0] = 2; // index one has zero weight
        bytes32 id = oldDay.idAt(backup);
        if (baseline) require(oldDay.proposer(oldDay, network, 6082, seed, id, mask, 0, 20, 0));
        else require(newDay.proposer(newDay, network, 6082, seed, id, mask, 0, 20, 0) == backup);
    }

    function testEmptyAndZeroWeight() external {
        this.open(rawRows);
        uint64 slot = 6082;
        uint256 h = uint256(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, slot, seed)));
        uint256 index = oldDay.pick(_mask(1), h % oldDay.w, false);
        bytes32 account = oldDay.accountAt(index);
        uint256[4] memory fallbackMask = _mask(1);
        uint64 total = oldDay.w;
        bytes memory rows = oldDay.loadRows();
        for (uint256 i; i < n; ++i) {
            if (oldDay.accountAt(i) == account) {
                fallbackMask[i >> 8] &= ~(uint256(1) << (i & 255));
                total -= Old.weightAt(rows, i);
            }
        }
        uint256 b = uint256(keccak256(abi.encode(keccak256("6529.ChainBackupProposer.v1"), network, slot, seed)));
        uint256 backup = oldDay.pick(fallbackMask, b % total, false);
        for (uint256 i; i < 2; ++i) {
            // This exact backup succeeds with no recorded keys. With one
            // recorded zero-weight key the fallback to all keys is disallowed.
            this.emptyVote(i == 0, false, backup);
            vm.expectRevert(Old.WrongProposer.selector);
            this.emptyVote(i == 0, true, backup);
        }
    }

    function outOfRange(bool baseline) external view {
        uint256[4] memory m = _mask(1);
        if (baseline) oldDay.pick(m, oldDay.w, false);
        else newDay.pick(m, newDay.w, false);
    }

    function testExclusiveUpperBound() external {
        this.open(rawRows);
        vm.expectRevert(Old.WrongProposer.selector);
        this.outOfRange(true);
        vm.expectRevert(Old.WrongProposer.selector);
        this.outOfRange(false);
    }

    function testWrongProposer() external {
        this.open(rawRows);
        for (uint256 i; i < 2; ++i) {
            vm.expectRevert(Old.WrongProposer.selector);
            this.invalid(i == 0, 6081, 20);
            vm.expectRevert(Old.WrongProposer.selector);
            this.invalid(i == 0, 6080, 20);
            vm.expectRevert(Old.WrongProposer.selector);
            this.invalid(i == 0, 6080, 21);
        }
    }
}

contract Pick256 is Pick {
    constructor() Pick(256) {}
}

contract Pick257 is Pick {
    constructor() Pick(257) {}
}

contract Pick1024 is Pick {
    constructor() Pick(1024) {}
}
