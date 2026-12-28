// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../src/StateV2.sol";

interface StateVm {
    function readFileBinary(string calldata) external view returns (bytes memory);
}

contract StateV2Test {
    StateVm constant vm = StateVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    struct Vector {
        bytes fields;
        bytes32 commitment;
    }

    function testThreeReleaseVectorsAndOutboxBinding() public view {
        Vector[] memory cases = abi.decode(vm.readFileBinary("fixtures/state.abi"), (Vector[]));
        require(cases.length == 3);
        for (uint256 i; i < cases.length; ++i) {
            StateFields memory fields = abi.decode(cases[i].fields, (StateFields));
            require(StateV2.hash(fields) == cases[i].commitment);
            fields.outboxRoot ^= bytes32(uint256(1));
            require(StateV2.hash(fields) != cases[i].commitment);
        }
    }
}
