// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFacts} from "./StateFacts.sol";
import {StateFactLink} from "./StateFactLink.sol";
import {EarlierFacts} from "./EarlierFacts.sol";
import {PackedFacts} from "./PackedFacts.sol";
import {EarlierFactsBase} from "./StateFacts.t.sol";
import {CompactLink} from "../compact/CompactLink.sol";
import {FinalizedState} from "./IStateBridge.sol";
import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {WalletTdhReader as Tdh} from "../../../src/r19/WalletTdhReader.sol";

/// Integration with the local compact native verifier and its explicit
/// h1847 start. This test never uses the fixed bridge from the reader tests.
contract StateFactsLinkTest is EarlierFactsBase {
    function setUp() public override {}

    function testCompactAdvanceAuthenticatesCurrentAndEarlierFacts() public {
        (CompactLink bridge, bytes memory evidence) = StateFactLink.bootstrap();
        reader = new StateFacts(bridge, StateFactLink.PIN);
        EarlierFacts archive = new EarlierFacts(bridge, StateFactLink.PIN);
        (bytes[] memory proofs, Tdh.Proofs memory daily) = _proofs();
        bytes[] memory keys = _keys();
        // The h1895 proof cannot be used until the end has been authenticated.
        vm.expectRevert(StateFacts.WrongSnapshot.selector);
        reader.values(ROOT, keys, proofs);
        StateFields memory state = _state();
        EarlierFacts.Evidence memory prior = _direct();
        vm.expectRevert(EarlierFacts.WrongEnd.selector);
        archive.value(ROOT, state, PRIOR, keys[6], prior);

        FinalizedState memory end = bridge.advance(evidence);
        require(end.blockRoot == ROOT && end.height == 1895 && end.epoch == 237 && end.rule == 7);
        require(end.stateRoot == StateV2.hash(state));
        _latest(keys, proofs, daily);
        _earlier(archive, state, keys[6], prior);
    }

    function _latest(bytes[] memory keys, bytes[] memory proofs, Tdh.Proofs memory daily) private {
        bytes[] memory records = reader.values(ROOT, keys, proofs);
        require(records.length == 12);
        for (uint256 i; i < records.length; ++i) {
            require((records[i].length > 0) == (i < 7 || i > 9));
        }
        // The native person has an eight-byte handle and one bound wallet.
        require(records[4].length == 68 && records[4][37] == 0x08 && records[4][58] == 0x01);
        require(records[3].length == 74 && records[3][73] == 0x00);
        require(keccak256(records[5]) == keccak256(abi.encodePacked(hex"010a0001", WALLET)));
        require(
            keccak256(records[10])
                == keccak256(abi.encodePacked(hex"07010001", int64(36), uint64(1893), uint8(0), uint32(0)))
        );
        PackedFacts packed = new PackedFacts(reader);
        bytes[] memory smaller = packed.values(ROOT, keys, packed.pack(keys, proofs));
        require(keccak256(abi.encode(smaller)) == keccak256(abi.encode(records)));
        (bytes32 principal, bool bound) = reader.identity(ROOT, WALLET, [proofs[3], proofs[4]]);
        require(bound && principal == PERSON);
        (int128 nic, uint64 count, bool stored) = reader.rating(ROOT, principal, 2, 0, proofs[6]);
        require(stored && count == 1 && nic == 36);
        (uint32 cycle,, Tdh.Standing memory wallet) = reader.walletTdh(ROOT, WALLET, daily);
        require(cycle == 20752 && wallet.walletTDH == 24540 && wallet.identityTDH == 24540 && wallet.walletCount == 1);
    }

    function _earlier(
        EarlierFacts archive,
        StateFields memory state,
        bytes memory key,
        EarlierFacts.Evidence memory prior
    ) private view {
        EarlierFacts.Fact memory first = archive.value(ROOT, state, OLDER, key, _historical());
        EarlierFacts.Fact memory second = archive.value(ROOT, state, PRIOR, key, prior);
        require(first.present && first.height == 1863 && first.finalizedEpoch == 233 && first.rule == 7);
        require(second.present && second.height == 1879 && second.finalizedEpoch == 235 && second.rule == 7);
        require(keccak256(first.record) == keccak256(abi.encodePacked(hex"07040001", int128(31), uint64(1))));
        require(keccak256(second.record) == keccak256(abi.encodePacked(hex"07040001", int128(27), uint64(1))));
    }
}
