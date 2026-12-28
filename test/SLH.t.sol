// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {SLH} from "../src/SLH.sol";

interface SigVm {
    function readFileBinary(string calldata) external view returns (bytes memory);
}

/// Differential checks against deterministic test-only OpenSSL 3.5 signatures.
contract SLHTest {
    SigVm constant vm = SigVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function verify(bytes32 pk, bytes32 message, bytes calldata signature) external view returns (bool) {
        return SLH.verify(pk, message, signature);
    }

    function unpack(bytes calldata blob) external pure returns (bytes32, bytes memory) {
        return (bytes32(blob[:32]), blob[32:]);
    }

    function testOpenSSLKnownAnswer() public view {
        (bytes32 pk, bytes memory sig) = this.unpack(vm.readFileBinary("fixtures/sig.bin"));
        require(this.verify(pk, 0, sig));
    }

    function testWrongKeyMessageAndLength() public view {
        (bytes32 pk, bytes memory sig) = this.unpack(vm.readFileBinary("fixtures/sig.bin"));
        require(!this.verify(pk, bytes32(uint256(1)), sig));
        require(!this.verify(bytes32(uint256(pk) ^ 1), 0, sig));
        require(!this.verify(pk, 0, bytes.concat(sig, hex"00")));
        require(!this.verify(pk, 0, hex"00"));
    }

    /// forge-config: default.fuzz.runs = 64
    function testFuzzBitChange(uint16 position, uint8 bit) public view {
        (bytes32 pk, bytes memory sig) = this.unpack(vm.readFileBinary("fixtures/sig.bin"));
        sig[position % sig.length] ^= bytes1(uint8(1 << (bit % 8)));
        require(!this.verify(pk, 0, sig));
    }
}
