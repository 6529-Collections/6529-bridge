// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeFinality} from "../src/NativeFinality.sol";
import {RehearsalVm} from "./NativeReplay.t.sol";

/// This test-only domain can observe the signed transfer. It has no executor.
contract IdentityObserver is NativeFinality {
    constructor(Anchor memory a)
        NativeFinality(
            a,
            0xf0b61a8005cf37d9b0481ac61ad9e2da4c75b8ffb5444fabadbabb7b61552cd7,
            bytes32(uint256(type(uint256).max / 255) * 4)
        )
    {}
}

contract IdentityObservationTest {
    RehearsalVm constant vm = RehearsalVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function load(string memory name) internal view returns (bytes memory) {
        return vm.readFileBinary(string.concat("fixtures/identity-", name, ".abi"));
    }

    function testEightNativeLinksOpenTransferObservation() external {
        IdentityObserver observer = new IdentityObserver(abi.decode(load("genesis"), (NativeFinality.Anchor)));
        bytes memory data = load("observation");
        require(bytes32(data) == 0x57f659bc17cab6f6d3d5a7919b8131cad84660bfcf552d313573f26ac5ab9382);
        for (uint256 i = 1; i <= 8; ++i) {
            (
                NativeFinality.Frame memory f,
                bytes memory rows,
                bytes memory votes,
                bytes memory proposer,
                bytes32 expected
            ) = abi.decode(load(vm.toString(i)), (NativeFinality.Frame, bytes, bytes, bytes, bytes32));
            if (i == 1) {
                (,, bytes32 nativeRoot,) = abi.decode(data, (bytes32, bytes32, bytes32, bytes32));
                require(nativeRoot == f.nativeRoot);
            }
            observer.advance(f, rows, votes, proposer);
            require(observer.tip() == expected);
        }
        require(observer.tip() == 0xd5a33c7b3dda2129904a3fda1348895e2cbba2d12d70df2b265bb236ea453efc);
        bytes32 leaf = keccak256(
            abi.encode(
                keccak256("6529.bridge.message.v1"),
                observer.domain(),
                observer.adapter(),
                uint64(1),
                uint64(1794641600),
                keccak256(data)
            )
        );
        require(leaf == 0x6af0ea9acf64591530abf9e3bc1669dc5483f0d1e1ba4c61c42db85c7ce3a61d);
        (bytes32 root,,) = observer.checkpoints(8);
        require(root == keccak256(abi.encode(keccak256("6529.OutboxRoot.v2"), uint256(1), leaf)));
    }
}
