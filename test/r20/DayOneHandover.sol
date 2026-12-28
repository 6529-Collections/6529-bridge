// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeRoster} from "../r19/native/NativeRoster.sol";
import {Handover} from "../../research/r20/Handover.sol";

/// Only the pinned laboratory chain emits a 0c29 under rule 1.
/// This reader cannot authorize an outbound application effect.
/// Keep the explicit old key check separate from the two proof costs.
contract DayOneHandover is Handover {
    bytes32 private constant ANCHOR = 0x5380bcceb38b9afd9d8fc7c268cbe816838aa0c3729e59b1b07583b97bc71620;
    bytes32 private constant FIRST = 0x516ed4ba07ca26c5b628970f588e9f05bc858e00a8a12b1590acda0a9b0077ca;
    NativeRoster.Day private prior;
    bytes32 private ordered;
    event KeysBound(bytes32 indexed root, bytes32 indexed keysHash, uint32 count);

    constructor(Origin memory source) Handover(source, 1792454400000, 300000, 79200000) {
        if (
            bootstrap != ANCHOR || network != 0x363532392d68616e646f7665722d6e61746976652d6c61622d763030312d3031
                || schedule != 0x41e6bc46e722ffad25af19556a35515193db1d56a68b7797d64c98edb313d5a0
                || (verifierVersion != 20 && verifierVersion != 21 && verifierVersion != 22)
        ) revert WrongOrigin();
    }

    function _sourceRule() internal pure override returns (uint32) {
        return 1;
    }

    function bind(NativeRoster.Entry[] calldata entries) external {
        NativeRoster.install(prior, 20746, FIRST, entries);
        bytes memory packed;
        for (uint256 i; i < entries.length; ++i) {
            packed = bytes.concat(packed, entries[i].pubkey);
        }
        ordered = keccak256(packed);
        emit KeysBound(prior.root, ordered, uint32(entries.length));
    }

    function keys(uint32 day) external view returns (bytes32, uint32) {
        if (day != 20746 || ordered == 0 || prior.root != FIRST) revert UnavailableTable();
        return (ordered, uint32(prior.ids.length));
    }
}
