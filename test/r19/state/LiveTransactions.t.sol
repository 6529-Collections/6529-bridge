// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {CompactLink} from "../compact/CompactLink.sol";
import {StateFactLink} from "./StateFactLink.sol";
import {FinalizedState} from "./IStateBridge.sol";
import {NativeHistory} from "./NativeHistory.sol";
import {NativeTransaction, NativeTransactionReader} from "./NativeTransaction.sol";

interface LiveTransactionsVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 reason) external;
}

/// Three public synthetic signed ratings on the frozen prooflive branch.
/// The same CompactLink endpoint serves both the facts and transaction proofs.
/// No fixed-state bridge or execution oracle supplies a result.
contract LiveTransactionsTest {
    LiveTransactionsVm private constant vm =
        LiveTransactionsVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant END = 0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0;
    bytes32 private constant STATE = 0xa0556f4e12bd0636695dbcbb815841638d827fe2c3267e1e2100c9b71bb6d0d8;
    bytes32 private constant FIXTURE = 0xc4e81a75c1691307b74a97f0710f2f9707be6839eb748030c83301a08ee994df;

    struct Proof {
        bytes ancestry;
        bytes header;
        bytes included;
        bytes paired;
    }

    struct Claim {
        uint64 height;
        bytes32 root;
        bytes32 id;
        bytes32 signatures;
        uint128 fee;
        uint64 ru;
    }

    function _ratings() private pure returns (Claim[3] memory claims) {
        // NIC set to 27, prior version 1439.
        claims[0] = Claim(
            1767,
            0xf0663803affee3fcc389d94dbe992cebdc4fa868aeda7c2366771a135d892d4c,
            0x9213b8c54f45b1493b837162931c93c06538c2f08930c8d758f3ef3ac3b9de07,
            0x390b7eb0c9516b81086430df3f7f73ece867fee8f2eddf4742a543572624c48c,
            3315200000000000,
            172600
        );
        // REP in category art set to 17, prior version 0.
        claims[1] = Claim(
            1804,
            0x1f61e7fcb72d82257cc070af6bc759eed8cf420262edf83eb6044d962449fa30,
            0x10da2c80ef53a8e74fcb7bb605348dbf07e86c42969353f0841aed9b502dbfc6,
            0xdc91739c042c9d62802d7b1cb92960bcce21d047f569ce4e451d9b7c2ac06dd3,
            4487200000000000,
            245550
        );
        // NIC set to 36, prior version 1767.
        claims[2] = Claim(
            1845,
            0xf29e73185e6b04bca7fd66a4e61ffe99433e6ea29e896461e719ea9fa855fd95,
            0xef5b25475b1df7acdfbb8160caefa640b077fbebc60d30195d159348771172cc,
            0xa4fed3558e4cd2a87f77ef2f6c96089bea581fd32e69baada42959178ff621e5,
            3198400000000000,
            165300
        );
    }

    function _assertRating(
        NativeTransactionReader reader,
        StateFields memory state,
        Proof memory p,
        Claim memory expected
    ) private view {
        NativeTransaction.Outcome memory found =
            reader.transaction(state, p.ancestry, p.header, 0, expected.id, p.included);
        require(!found.hasResult && found.height == expected.height);
        require(found.blockRoot == expected.root && found.signaturesHash == expected.signatures);

        NativeTransaction.Outcome memory paired =
            reader.transaction(state, p.ancestry, p.header, 0, expected.id, p.paired);
        require(paired.hasResult && paired.height == found.height);
        require(paired.blockRoot == found.blockRoot && paired.signaturesHash == found.signaturesHash);
        require(
            paired.code == 0 && paired.detail == 0 && paired.feePaid == expected.fee && paired.ruUsed == expected.ru
        );
    }

    function testThreePairedRatingsAtOneCompactCheckpoint() external {
        (CompactLink bridge, bytes memory evidence) = StateFactLink.bootstrapLive();
        NativeTransactionReader reader = new NativeTransactionReader(bridge, StateFactLink.LIVE_PIN);
        bytes memory data = vm.readFileBinary("fixtures/r19/state/prooflive-transactions.abi");
        require(sha256(data) == FIXTURE);
        (StateFields memory state, Proof[3] memory proofs) = abi.decode(data, (StateFields, Proof[3]));
        Claim[3] memory ratings = _ratings();
        // A is earlier than these transactions. Its accumulator cannot open them.
        vm.expectRevert(NativeHistory.WrongAncestor.selector);
        reader.transaction(state, proofs[0].ancestry, proofs[0].header, 0, ratings[0].id, proofs[0].included);

        FinalizedState memory e = bridge.advance(evidence);
        require(e.height == 1855 && e.epoch == 232 && e.slot == 1856 && e.blockRoot == END);
        require(e.stateRoot == STATE && StateV2.hash(state) == STATE);
        for (uint256 i; i < 3; ++i) {
            _assertRating(reader, state, proofs[i], ratings[i]);
        }
        require(bridge.latest().blockRoot == END);

        // An inclusion proof for the other NIC update names a different body.
        vm.expectRevert(NativeTransaction.WrongBody.selector);
        reader.transaction(state, proofs[0].ancestry, proofs[0].header, 0, ratings[0].id, proofs[2].included);

        // Change only the recorded fee, leaving the valid transaction opening intact.
        Proof memory art = proofs[1];
        art.paired[art.included.length + 21] ^= 0x01;
        vm.expectRevert(NativeTransaction.WrongResult.selector);
        reader.transaction(state, art.ancestry, art.header, 0, ratings[1].id, art.paired);
    }
}
