// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {OrderedKeys} from "./OrderedKeys.sol";

contract ProbePage {
    constructor(bytes memory input) {
        bytes memory code = bytes.concat(hex"00", input);
        assembly ("memory-safe") {
            return(add(code, 32), mload(code))
        }
    }
}

/// Unit test only. No enrollment or authority. Run by eth_call.
contract OrderProbe {
    constructor() {
        require(block.chainid == 31337);
    }

    function check(bytes calldata full, bytes calldata last, bytes calldata order) external returns (bool) {
        require(block.chainid == 31337 && full.length == 18400 && last.length == 184);
        address[] memory pages = new address[](2);
        pages[0] = address(new ProbePage(full));
        pages[1] = address(new ProbePage(last));
        return OrderedKeys.valid(pages, 101, order);
    }
}
