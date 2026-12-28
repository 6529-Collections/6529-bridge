// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {WindowTestBase} from "./ValidatorWindow.t.sol";
import {ValidatorWindow as Window} from "./ValidatorWindow.sol";
import {WindowReader} from "./WindowReader.sol";

contract ValidatorNicTest is WindowTestBase {
    // Both signer sets enrolled against the same native block at epoch 186.
    bytes32 constant REFERENCE = 0x6a6d419ec796a6b21503c85fa5f90597dca71458559a54233aba4079ca997007;
    bytes32 constant NATIVE = 0xf264fef2dbfaf0c230acff89b680d1d0ae2470e4d77f9a77623a5ec80cf91c2c;

    struct Read {
        address wallet;
        bytes[3] proofs;
    }

    function replay(bytes32 pin, string memory file, string memory evidence) private {
        (Window.Start memory start, Window.Frame[8] memory frames) =
            abi.decode(vm.readFileBinary(file), (Window.Start, Window.Frame[8]));
        Read[8] memory r = abi.decode(vm.readFileBinary(evidence), (Read[8]));
        install(pin, start);
        vm.expectRevert(WindowReader.NoSample.selector);
        reader.nicAtLatest(r[0].wallet, r[0].proofs);
        bytes32 subject;
        for (uint256 i; i < 8; ++i) {
            ensureNext(frames[i], i);
            (bytes32 principal, int128 nic, uint64 raters) = reader.nicAtLatest(r[i].wallet, r[i].proofs);
            if (i == 0) subject = principal;
            require(principal != 0 && principal == subject && r[i].wallet == r[0].wallet && raters == 1);
            require(feed.rule() == (i < 3 ? 6 : 7));
            require(nic == (i < 5 ? int128(31) : i == 5 ? int128(27) : int128(36)));
            if (i > 0) {
                vm.expectRevert(StateProof.WrongBlock.selector);
                reader.nicAtLatest(r[i - 1].wallet, r[i - 1].proofs);
            }
        }
        require(feed.epoch() == 250);
    }

    function testReferenceSignedNic() public {
        replay(REFERENCE, "fixtures/r19/block-nic.abi", "fixtures/r19/block-nic-readings.abi");
    }

    function testNativeSignedNic() public {
        replay(NATIVE, "fixtures/r19/block-nic-native.abi", "fixtures/r19/block-nic-native-readings.abi");
    }

    function testSeatsCannotBeMixedAcrossEnrollments() public {
        (Window.Start memory start, Window.Frame[8] memory frames) =
            abi.decode(vm.readFileBinary("fixtures/r19/block-nic.abi"), (Window.Start, Window.Frame[8]));
        (, Window.Frame[8] memory other) =
            abi.decode(vm.readFileBinary("fixtures/r19/block-nic-native.abi"), (Window.Start, Window.Frame[8]));
        install(REFERENCE, start);
        vm.expectRevert(Window.BadVote.selector);
        feed.submit(other[0]);
        require(feed.next() == 0 && feed.latest() == start.root);
        ensureNext(frames[0], 0);
    }
}
