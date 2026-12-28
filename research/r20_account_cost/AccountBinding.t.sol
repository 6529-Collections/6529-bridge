// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {AccountBinding} from "./AccountBinding.sol";
import {R20Weights} from "../r20_weights/R20Weights.sol";
import {FourSeats} from "./FourSeats.sol";

interface Vm {
    function expectRevert(bytes4 selector) external;
}

contract AccountTest {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes constant ROWS = hex"000000000000000b02000000000000001602000000000000002102000000000000002c02";

    function scenario(bool changed, bool pairs, bool swap) private returns (AccountBinding b, R20Weights weights) {
        FourSeats f = new FourSeats(changed, pairs, swap);
        weights = new R20Weights(f, f.bootstrap(), address(f).codehash);
        b = new AccountBinding(f, address(f).codehash, weights, address(weights).codehash, pairs);
    }

    function testV1PassesWeightsButMovedAccountRefusesBinding() public {
        (AccountBinding b, R20Weights weights) = scenario(true, false, false);
        weights.open(20747, ROWS);
        vm.expectRevert(AccountBinding.WrongRoot.selector);
        b.bind();
        require(b.boundRoot() == 0);
    }

    function testPairsMovedAccountRefusesOpening() public {
        (AccountBinding b, R20Weights weights) = scenario(true, true, false);
        vm.expectRevert(R20Weights.DifferentKeys.selector);
        weights.open(20747, ROWS);
        vm.expectRevert(R20Weights.Unavailable.selector);
        b.bind();
        require(b.boundRoot() == 0);
    }

    function testV1RejectsChangedOldKeyOrder() public {
        (AccountBinding b, R20Weights weights) = scenario(false, false, true);
        weights.open(20747, ROWS);
        vm.expectRevert(AccountBinding.WrongRoot.selector);
        b.bind();
        require(b.boundRoot() == 0);
    }

    function testCannotReadVersionOneAsPairs() public {
        FourSeats f = new FourSeats(false, false, false);
        R20Weights weights = new R20Weights(f, f.bootstrap(), address(f).codehash);
        vm.expectRevert(AccountBinding.Unavailable.selector);
        new AccountBinding(f, address(f).codehash, weights, address(weights).codehash, true);
    }

    function testSameAccounts() public {
        for (uint256 i; i < 2; ++i) {
            (AccountBinding b, R20Weights weights) = scenario(false, i == 1, false);
            weights.open(20747, ROWS);
            b.bind();
            require(b.boundRoot() == b.window().authorized(20747));
            vm.expectRevert(AccountBinding.AlreadyBound.selector);
            b.bind();
        }
    }
}
