// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointFixture} from "./CheckpointFixture.sol";
import {OutboxFixture, OutboxJson} from "../OutboxFixture.sol";
import {Outbox} from "../../src/r19/Outbox.sol";

/// The signed history has one four-entry outbox from height two onward.
/// Read its native entry fields and build each path from the four leaf IDs.
/// Only the checkpoint verifier supplies the root to the register.
abstract contract HistoryOutbox is CheckpointFixture {
    string internal assetJson;
    bytes32[4] private leaf;

    function loadOutbox() internal {
        loadHistory();
        assetJson = cpVm.readFile("fixtures/r19/finality/assets.json");
        require(cpVm.parseJsonBytes32(assetJson, ".networkId") == replay.NETWORK());
        require(cpVm.parseJsonUint(assetJson, ".destinationChainId") == block.chainid);
        bytes32[] memory ids = OutboxJson(address(cpVm)).parseJsonBytes32Array(historyJson, ".outboxIds");
        require(ids.length == 4);
        for (uint256 i; i < 4; ++i) {
            leaf[i] = ids[i];
        }
    }

    function opening(uint64 index, bytes32 blockRoot)
        internal
        view
        returns (Outbox.Entry memory e, Outbox.Proof memory p, bytes32 id)
    {
        string memory path = string.concat(".entries[", cpVm.toString(index), "]");
        string memory json = assetJson;
        e = OutboxFixture.readEntry(json, path);
        id = Outbox.entryId(replay.NETWORK(), 31337, e);
        require(e.index == index && leaf[index] == id);
        require(cpVm.parseJsonBytes32(json, string.concat(path, ".entryId")) == id);
        require(keccak256(cpVm.parseJsonBytes(json, string.concat(path, ".payload"))) == e.dataHash);
        p.blockRoot = blockRoot;
        p.count = 4;
        p.siblings = new bytes32[](2);
        p.siblings[0] = leaf[index ^ 1];
        uint256 other = index < 2 ? 2 : 0;
        p.siblings[1] = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), leaf[other], leaf[other + 1]));
        bytes32[] memory expected =
            OutboxJson(address(cpVm)).parseJsonBytes32Array(json, string.concat(path, ".siblings"));
        require(cpVm.parseJsonUint(json, string.concat(path, ".count")) == p.count);
        require(keccak256(abi.encode(expected)) == keccak256(abi.encode(p.siblings)));
    }
}
