// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ThousandOpenings} from "../thousand_link/ThousandOpenings.sol";
import {ThousandDuties} from "../thousand_roles/ThousandDuties.sol";
import {DescriptorBody as Body} from "./DescriptorBody.sol";
import {DescriptorRequest, IFrameKeys} from "./DescriptorRequest.sol";
import {GrantKeys} from "./GrantKeys.sol";

/// Expected public digest only. The offline verifier must separately pin
/// and verify the grant program, which uses different inputs from the
/// indexed version. A request never authenticates an application value.
contract GrantRequest is DescriptorRequest {
    bytes32 public immutable grantPin;
    bytes32 public immutable config;

    constructor(GrantKeys k, ThousandOpenings o, bytes32 pin) DescriptorRequest(IFrameKeys(address(k)), o, pin) {
        grantPin = k.assignmentPin();
        config = ThousandDuties(k.duties()).configPin();
        if (config == 0 || grantPin == 0) revert BadStart();
    }

    function _digest(Body.Row[9] memory rows) internal view override returns (bytes32) {
        return keccak256(
            abi.encode(keccak256("6529.Pilot.GrantFrames.v1"), count, config, grantPin, roster, uint256(9), rows)
        );
    }
}
