// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointReplay, MappedReplay} from "./CheckpointReplay.sol";

interface CheckpointVm {
    function readFile(string calldata path) external view returns (string memory);
    function parseJson(string calldata json, string calldata path) external pure returns (bytes memory);
    function parseJsonBytes(string calldata json, string calldata path) external pure returns (bytes memory);
    function parseJsonBytes32(string calldata json, string calldata path) external pure returns (bytes32);
    function parseJsonUint(string calldata json, string calldata path) external pure returns (uint256);
    function toString(uint256 value) external pure returns (string memory);
    function warp(uint256 time) external;
    function prank(address sender) external;
    function expectRevert(bytes4 reason) external;
}

/// Shared loader for the offline histories. The relay consumes signed
/// inputs only. Expected finality, tallies and block roots stay in the tests.
abstract contract CheckpointFixture {
    CheckpointVm internal constant cpVm = CheckpointVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    CheckpointReplay internal replay;
    string internal historyJson;
    mapping(uint64 => bytes) internal encodedFrames;

    function loadHistory() internal {
        string memory json = cpVm.readFile("fixtures/r19/finality/history.json");
        historyJson = json;
        require(cpVm.parseJsonUint(json, ".blockCount") == 34 && cpVm.parseJsonUint(json, ".rosterCount") == 3);
        for (uint64 slot = 1; slot <= 34; ++slot) {
            string memory path = string.concat(".blocks[", cpVm.toString(slot - 1), "]");
            CheckpointReplay.Frame memory frame = readFrame(json, path);
            encodedFrames[slot] = abi.encode(frame);
        }
        replay = new MappedReplay();
        checkProfile(json, 36000000);
        replay.openRoster(20769, rosterAt(0));
        cpVm.warp(replay.START() / 1000 + 12);
    }

    function readAuxiliary(string memory json, string memory path) internal pure virtual returns (bytes[] memory) {
        return abi.decode(cpVm.parseJson(json, string.concat(path, ".auth")), (bytes[]));
    }

    function readFrame(string memory json, string memory path)
        internal
        pure
        returns (CheckpointReplay.Frame memory frame)
    {
        frame.auxiliary = readAuxiliary(json, path);
        frame.randao = cpVm.parseJsonBytes(json, string.concat(path, ".randaoUncompressed"));
        frame.context = cpVm.parseJsonBytes(json, string.concat(path, ".context"));
        frame.header = cpVm.parseJsonBytes(json, string.concat(path, ".header"));
        frame.proposal = cpVm.parseJsonBytes(json, string.concat(path, ".proposalUncompressed"));
        frame.state = cpVm.parseJsonBytes(json, string.concat(path, ".state"));
        frame.votes = new CheckpointReplay.Vote[](cpVm.parseJsonUint(json, string.concat(path, ".voteCount")));
        for (uint256 i; i < frame.votes.length; ++i) {
            string memory v = string.concat(path, ".votes[", cpVm.toString(i), "]");
            frame.votes[i] = CheckpointReplay.Vote({
                encoded: cpVm.parseJsonBytes(json, string.concat(v, ".encoded")),
                keyIndices: abi.decode(cpVm.parseJson(json, string.concat(v, ".keyIndices")), (uint32[])),
                uncompressed: cpVm.parseJsonBytes(json, string.concat(v, ".uncompressed"))
            });
        }
    }

    function checkProfile(string memory json, uint64 fixMs) internal view {
        require(cpVm.parseJsonBytes32(json, ".anchorRoot") == replay.ANCHOR());
        require(cpVm.parseJsonBytes32(json, ".anchorMix") == replay.initialMix());
        require(cpVm.parseJsonBytes32(json, ".rules.scheduleRoot") == replay.SCHEDULE());
        require(cpVm.parseJsonBytes32(json, ".rosters[0].root") == replay.FIRST_ROSTER());
        require(
            cpVm.parseJsonUint(json, ".rules.proposerWindowEpochs") == 4
                && cpVm.parseJsonUint(json, ".rules.voteInclusionEpochs") == 2
        );
        require(
            cpVm.parseJsonUint(json, ".rules.committeeCap") == 3
                && cpVm.parseJsonUint(json, ".rules.maxCommitteesPerSlot") == 4
        );
        require(cpVm.parseJsonUint(json, ".rules.rosterFixMs") == fixMs);
        require(cpVm.parseJsonBytes32(json, ".rules.network") == replay.NETWORK());
        require(cpVm.parseJsonUint(json, ".rules.startMs") == replay.START());
        require(cpVm.parseJsonUint(json, ".rules.slotMs") == replay.SLOT());
        require(cpVm.parseJsonUint(json, ".rules.slotsPerEpoch") == 2);
        require(
            cpVm.parseJsonUint(json, ".rules.finalityNum") == 2 && cpVm.parseJsonUint(json, ".rules.finalityDen") == 3
        );
        require(cpVm.parseJsonUint(json, ".rules.floorNum") == 1 && cpVm.parseJsonUint(json, ".rules.floorDen") == 2);
    }

    function rosterAt(uint256 index) internal view returns (CheckpointReplay.Entry[] memory) {
        string memory path = string.concat(".rosters[", cpVm.toString(index), "].entries");
        return abi.decode(cpVm.parseJson(historyJson, path), (CheckpointReplay.Entry[]));
    }

    function frameAt(uint64 slot) internal view returns (CheckpointReplay.Frame memory) {
        return abi.decode(encodedFrames[slot], (CheckpointReplay.Frame));
    }

    function replayTo(uint64 through) internal {
        require(through <= 34 && through >= replay.height());
        for (uint64 slot = replay.height() + 1; slot <= through; ++slot) {
            if (slot == 24) replay.openRoster(20770, rosterAt(1));
            uint64 arrival = (replay.START() + replay.SLOT() * slot) / 1000 + 12;
            if (arrival > block.timestamp) cpVm.warp(arrival);
            replay.relay(frameAt(slot));
        }
    }
}
