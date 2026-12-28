// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IPairPlan, IIdentityBook, PairWeights, PairSource} from "./PairWeights.sol";
import {R20Weights} from "../r20_weights/R20Weights.sol";
import {PairBook} from "./PairBook.sol";

contract TestPairInput is IPairPlan, IIdentityBook {
    error Unavailable();
    uint256 immutable mode;
    bytes32 public constant override(IPairPlan, IIdentityBook) bootstrap = keccak256("isolated version check");

    constructor(uint256 scenario) {
        mode = scenario;
    }

    function schema() external view returns (bytes4) {
        return mode == 1 ? bytes4(0x0c290001) : bytes4(0x0c290002);
    }

    function pairRoots(uint32 day) external view returns (bytes32, bytes32) {
        require(day == 101 || day == 102);
        return (bytes32(uint256(mode == 2 ? 999 : day - 1)), bytes32(uint256(day)));
    }

    function pairTable(uint32 day) external view returns (bytes32, bytes32, uint32, uint64, uint64, uint64) {
        require(day == 101 || day == 102);
        return (
            mode == 3 ? keccak256("moved") : keccak256("prior"),
            keccak256(abi.encodePacked(uint64(7), hex"02")),
            1,
            7,
            7,
            0
        );
    }

    function identities(uint32 day) external view returns (bytes32, bytes32, uint32) {
        if (day == 100) return (bytes32(uint256(day)), keccak256("prior"), 1);
        if (day == 101 && mode == 3) return (bytes32(uint256(day)), keccak256("moved"), 1);
        revert Unavailable();
    }
}

interface Vm {
    function expectRevert(bytes4 code) external;
}

contract PairWeightsTest {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes constant ROW = hex"000000000000000702";

    function deploy(uint256 mode) private returns (PairWeights) {
        TestPairInput p = new TestPairInput(mode);
        return new PairWeights(p, p.bootstrap(), address(p).codehash, p, address(p).codehash);
    }

    function testVersionOneCannotSupplyPairPlan() public {
        TestPairInput p = new TestPairInput(1);
        bytes32 code = address(p).codehash;
        bytes32 anchor = p.bootstrap();
        vm.expectRevert(PairSource.WrongPlan.selector);
        new PairWeights(p, anchor, code, p, code);
        vm.expectRevert(PairBook.WrongOrigin.selector);
        new PairBook(p, anchor, code);
    }

    function testPriorMustHaveSameRoot() public {
        PairWeights w = deploy(2);
        vm.expectRevert(R20Weights.DifferentKeys.selector);
        w.open(101, ROW);
    }

    function testTwoDaysAndFailedFreshChoice() public {
        PairWeights w = deploy(0);
        vm.expectRevert(TestPairInput.Unavailable.selector);
        w.open(102, ROW);
        vm.expectRevert(TestPairInput.Unavailable.selector);
        w.openFresh(101, ROW);
        require(!w.fresh(101));
        w.open(101, ROW);
        w.open(102, ROW);
        (bytes32 root, bytes32 digest, uint32 count) = w.identities(102);
        require(root == bytes32(uint256(102)) && digest == keccak256("prior") && count == 1);
        vm.expectRevert(R20Weights.AlreadyOpen.selector);
        w.openFresh(102, ROW);
        require(!w.fresh(102));
    }

    function testMovedAccountNeedsCurrentRoot() public {
        PairWeights w = deploy(3);
        vm.expectRevert(R20Weights.DifferentKeys.selector);
        w.open(101, ROW);
        w.openFresh(101, ROW);
        require(w.fresh(101));
        w.open(102, ROW);
        (bytes32 root, bytes32 digest,) = w.identities(102);
        require(root == bytes32(uint256(102)) && digest == keccak256("moved"));
    }
}
