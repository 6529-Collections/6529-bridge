// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {ShsVm} from "./NativeShs.t.sol";
import {ShsLink} from "./ShsLink.sol";
import {ShsOpenings} from "./ShsOpenings.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";

contract ShsOpeningsTest {
    ShsVm private constant VM = ShsVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    ShsOpenings private verifier;

    function setUp() public {
        verifier = new ShsOpenings();
    }

    function _samples() private view returns (bytes[] memory encoded) {
        uint64[] memory starts;
        uint64[] memory epochs;
        bytes memory raw = VM.readFileBinary("fixtures/r19/shs/links-01.abi");
        require(sha256(raw) == 0x4ab24372a4003e5a556eed38d92a0ddc57accfc7b3a0d9c6c208aaa58b56ebda);
        (starts, epochs, encoded) = abi.decode(raw, (uint64[], uint64[], bytes[]));
        require(encoded.length >= 3 && epochs.length == encoded.length && starts.length == encoded.length);
        for (uint256 i; i < 3; ++i) {
            require(starts[i] == 264 && epochs[i] == i + 36);
        }
    }

    function _inputs(bytes memory data) private pure returns (bytes32 root, bytes[] memory proofs) {
        ShsLink.Link memory link = abi.decode(data, (ShsLink.Link));
        root = Wire.blockRoot(link.parent.state, link.parent.fieldsHash);
        proofs = link.proofs;
    }

    function testThreeNativeParentStatesAndRealizedFinality() public view {
        // Keccak of ABI Base from each native export's after-state, OR of
        // included voter indices and the seeds selected at P, T and H.
        bytes32[3] memory expected = [
            bytes32(0x63b3cee27bb521ff6b0b03c3eca4305b02ad45d06d182dad92b379fd732180ac),
            0x854006679612d4c0d4365831d1651c75d3ec96c0ac8aa78ff138aaa39ddbb170,
            0xe9f8dffbe8d9872302e24572523e0d7cf9d6205e464f3d9f5cbc09fe8524881d
        ];
        bytes[] memory data = _samples();
        ShsOpenings.Base memory prior;
        for (uint64 i; i < 3; ++i) {
            (bytes32 root, bytes[] memory proofs) = _inputs(data[i]);
            ShsOpenings.Base memory b = verifier.base(root, 36 + i, proofs);
            require(keccak256(abi.encode(b)) == expected[i]);
            require(b.ffg.current.epoch == i + 36);
            if (i != 0) require(b.previousSeed == prior.seed && b.seed == prior.mix);
            verifier.realized(root, proofs[0], b.ffg);
            prior = b;
        }
    }

    function testNoSubstitutionAcrossEpochsOrBlocks() public {
        bytes[] memory data = _samples();
        (bytes32 root, bytes[] memory proofs) = _inputs(data[0]);
        (, bytes[] memory later) = _inputs(data[1]);
        VM.expectRevert(ShsOpenings.BadOpening.selector);
        verifier.base(root, 37, proofs);
        VM.expectRevert(ShsOpenings.BadOpening.selector);
        verifier.base(root, 36, new bytes[](5));
        VM.expectRevert(ShsOpenings.BadOpening.selector);
        verifier.base(root, 36, new bytes[](7));
        for (uint256 i; i < proofs.length; ++i) {
            bytes memory save = proofs[i];
            proofs[i] = later[i];
            VM.expectRevert(StateProof.WrongBlock.selector);
            verifier.base(root, 36, proofs);
            proofs[i] = save;
        }
    }

    function testExactKeyAtEachPosition() public {
        (bytes32 root, bytes[] memory proofs) = _inputs(_samples()[0]);
        for (uint256 i = 1; i < proofs.length; ++i) {
            bytes memory save = proofs[i];
            proofs[i] = proofs[i == 2 || i == 5 ? i - 1 : i + 1];
            VM.expectRevert(StateProof.WrongKey.selector);
            verifier.base(root, 36, proofs);
            proofs[i] = save;
        }
    }

    function testRealizationMustMatchEveryField() public {
        (bytes32 root, bytes[] memory proofs) = _inputs(_samples()[0]);
        ShsOpenings.Base memory b = verifier.base(root, 36, proofs);
        ++b.ffg.previousWeight;
        VM.expectRevert(ShsOpenings.BadOpening.selector);
        verifier.realized(root, proofs[0], b.ffg);
        --b.ffg.previousWeight;
        b.ffg.finalized.root ^= bytes32(uint256(1));
        VM.expectRevert(ShsOpenings.BadOpening.selector);
        verifier.realized(root, proofs[0], b.ffg);
        VM.expectRevert(StateProof.WrongKey.selector);
        verifier.realized(root, proofs[1], b.ffg);
    }
}
