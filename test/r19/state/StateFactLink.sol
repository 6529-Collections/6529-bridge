// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "../compact/CompactLink.sol";
import {LinkProofs} from "../compact/LinkProofs.sol";

interface LinkFixtureVm {
    function readFileBinary(string calldata) external view returns (bytes memory);
}

/// Shared test input for an authenticated advance from a pinned local start.
/// The file hash checks reproducibility. CompactLink checks the actual evidence.
library StateFactLink {
    LinkFixtureVm private constant VM = LinkFixtureVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 internal constant PIN = 0x2cc9ea72d7a9d0e039d00555818bf116ac35b5d2657e69b09d4840b184c309a2;
    bytes32 internal constant LIVE_PIN = 0xae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1;
    bytes32 internal constant LIVE_START = 0xa8b6f38912fc57c649e5a37d36a99c33c0628a67ec7b6342ec19ffde315fb0e4;

    function bootstrap() internal returns (CompactLink bridge, bytes memory evidence) {
        bytes memory data = VM.readFileBinary("fixtures/r19/compact/proofnic.abi");
        require(sha256(data) == 0x918ee29562be6924a0e21bf0a6a78344f95962edfb17a8d97056f3cab6e18784);
        (bridge, evidence) = _start(data, PIN);
        require(bridge.latest().height == 1847);
    }

    function bootstrapLive() internal returns (CompactLink bridge, bytes memory evidence) {
        bytes memory data = VM.readFileBinary("fixtures/r19/state/prooflive-link.abi");
        require(sha256(data) == 0xaca550111eddf6d5ca833570c5dfb43aed29b32535875a60a70286ef19782e0c);
        (bridge, evidence) = _start(data, LIVE_PIN);
        require(bridge.latest().height == 1743);
        require(bridge.latest().blockRoot == 0x197906b575cb4df72db2ad0a2f9140b34f4c95206459a4f49a1757bf69561b2c);
    }

    function _start(bytes memory data, bytes32 pin) private returns (CompactLink bridge, bytes memory evidence) {
        CompactLink.Start memory start;
        CompactLink.Point memory initial;
        (start, initial, evidence) = abi.decode(data, (CompactLink.Start, CompactLink.Point, bytes));
        if (pin == LIVE_PIN) require(keccak256(abi.encode(start)) == LIVE_START);
        bridge = new CompactLink(pin, start, initial, new LinkProofs());
    }
}
