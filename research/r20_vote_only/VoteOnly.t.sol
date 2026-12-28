// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {VoteOnly} from "./VoteOnly.sol";
import {IR20Roots} from "../r20_weights/IR20Roots.sol";
import {R20Weights} from "../r20_weights/R20Weights.sol";

contract Cases is IR20Roots {
    error Missing();

    bytes32 public constant bootstrap = bytes32(uint256(7));

    constructor(uint256 domain) {
        require(domain == 31337 && block.chainid == domain);
    }

    function rows(uint32 day) public pure returns (bytes memory) {
        if (day == 3) return abi.encodePacked(uint64(5), hex"01", uint64(0), hex"02", uint64(0), hex"00");
        if (day == 4) return abi.encodePacked(uint64(5), hex"01", uint64(2), hex"02", uint64(4), hex"00");
        if (day == 9) return abi.encodePacked(uint64(1), hex"03", bytes18(0));
        if (day == 10) return abi.encodePacked(uint64(0), hex"02", bytes18(0));
        if (day == 11) return abi.encodePacked(type(uint64).max, hex"02", uint64(2), hex"02", bytes9(0));
        return abi.encodePacked(uint64(2), hex"02", uint64(1), hex"02", uint64(1), hex"01");
    }

    function table(uint32 day) external pure returns (bytes32 k, bytes32 h, uint32 n, uint64 w, uint64 x, uint64 f) {
        if (day == 0 || day > 13) revert Missing();
        k = bytes32(uint256(day == 13 ? 2 : 1));
        h = keccak256(rows(day));
        (n, w, x, f) = (3, 4, 3, 1);
        if (day == 3) (w, x, f) = (5, 0, 5);
        if (day == 4) (w, x, f) = (11, 2, 5);
        if (day == 12) n = 4;
        if (day == 6) w = 3;
        if (day == 7) x = 2;
        if (day == 8) f = 0;
        if (day == 9) (n, w, x, f) = (3, 1, 0, 0);
        if (day == 10) (n, w, x, f) = (3, 0, 0, 0);
        if (day == 11) (n, w, x, f) = (3, 1, 1, 0);
    }
}

interface Vm {
    function expectRevert(bytes4 selector) external;
}

contract VoteOnlyTest {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    Cases provider;
    VoteOnly calc;
    R20Weights cache;

    function setUp() public {
        provider = new Cases(31337);
        cache = new R20Weights(provider, provider.bootstrap(), address(provider).codehash);
        calc = new VoteOnly(provider, provider.bootstrap(), address(provider).codehash, cache, address(cache).codehash);
        for (uint32 day = 2; day <= 4; ++day) {
            cache.open(day, provider.rows(day));
        }
    }

    function both(uint32 day, bytes memory mask, uint64 want, bool ok) private view {
        (uint64 value, bool result) = calc.direct(day, mask, provider.rows(day));
        require(value == want && result == ok);
        (value, result) = calc.cached(day, mask);
        require(value == want && result == ok);
    }

    function testActiveFirstAndStrictThreshold() public view {
        both(2, hex"00", 0, false);
        both(2, hex"05", 2, false);
        both(2, hex"06", 1, false);
        both(2, hex"07", 3, true);
        // W-F dominates. A nonfirst inactive key affects the denominator only.
        both(4, hex"07", 2, false);
    }

    function testAbsentVersusPresentWithNoCredit() public {
        both(3, hex"07", 0, false);
        vm.expectRevert(Cases.Missing.selector);
        calc.direct(20, hex"07", hex"00");
        vm.expectRevert(R20Weights.Unavailable.selector);
        calc.cached(20, hex"07");
    }

    function testDifferentProgramOrCache() public {
        Cases other = new Cases(31337);
        bytes32 boot = provider.bootstrap();
        vm.expectRevert(VoteOnly.DifferentProgram.selector);
        new VoteOnly(other, boot, address(other).codehash, cache, address(cache).codehash);
        vm.expectRevert(VoteOnly.DifferentProgram.selector);
        new VoteOnly(provider, boot, address(provider).codehash, cache, bytes32(uint256(1)));
        vm.expectRevert(VoteOnly.DifferentProgram.selector);
        new VoteOnly(provider, boot, bytes32(uint256(1)), cache, address(cache).codehash);
        vm.expectRevert(VoteOnly.DifferentProgram.selector);
        new VoteOnly(provider, bytes32(uint256(1)), address(provider).codehash, cache, address(cache).codehash);
    }

    function testNoPageDependency() public {
        VoteOnly alone =
            new VoteOnly(provider, provider.bootstrap(), address(provider).codehash, R20Weights(address(0)), 0);
        (uint64 value, bool ok) = alone.direct(2, hex"03", provider.rows(2));
        require(value == 3 && ok);
        vm.expectRevert(VoteOnly.DifferentProgram.selector);
        alone.cached(2, hex"03");
    }

    function testCountTotalsFlagsOverflowKeys() public {
        for (uint32 day = 6; day <= 13; ++day) {
            bytes memory data = provider.rows(day);
            vm.expectRevert(VoteOnly.DifferentTable.selector);
            calc.direct(day, hex"01", data);
            vm.expectRevert(day == 13 ? R20Weights.DifferentKeys.selector : R20Weights.BadWeightTable.selector);
            cache.open(day, data);
        }
    }

    function testTailOrLengthMismatch() public {
        bytes memory data = provider.rows(2);
        vm.expectRevert(VoteOnly.InvalidMask.selector);
        calc.direct(2, hex"08", data);
        vm.expectRevert(VoteOnly.InvalidMask.selector);
        calc.cached(2, hex"08");
        vm.expectRevert(VoteOnly.InvalidMask.selector);
        calc.direct(2, hex"", data);
        vm.expectRevert(VoteOnly.InvalidMask.selector);
        calc.cached(2, hex"0100");
        vm.expectRevert(VoteOnly.DifferentTable.selector);
        calc.direct(3, hex"01", data);
    }
}
