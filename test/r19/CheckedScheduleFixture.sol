// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointReplay} from "./CheckpointReplay.sol";
import {CheckpointFixture} from "./CheckpointFixture.sol";

/// Only the contiguous Rule Set 19 run is replayed. The checked validator
/// constructs the parent at height 7 before the gap. Its mix supplies the
/// first two epoch draws. The pin also includes the initial active roster.
abstract contract PostGapReplay is CheckpointReplay {
    constructor(bytes32 schedule, uint64 endSlot)
        CheckpointReplay(Profile({
                parent: 0xd7f2939e04a075e051c17910282477b6536308677ba09c825c9a48bd4388dd6d,
                schedule: schedule,
                initialRoster: 0x7036b5b55ce77fc0a76f2b9c3813e7786a18b8943a165b8e74c75ad71e541844,
                initialMix: 0xf73ad564fabd08771072b5cadee24ef71fe8f2f47967fcbea6699ced5aa9a438,
                parentHeight: 7,
                firstSlot: 432,
                lastSlot: endSlot,
                fixSlot: 12
            }))
    {
        current = Point(1, 0xa9e7eeadd5e56de2a3547ef3b0fcd87131d73c0d97fea06b8493ba21ee82833e);
        previous = current;
    }
}

contract CheckedScheduleReplay is PostGapReplay {
    constructor() PostGapReplay(0xd80d275e45245feee8f7241ed23fcc789f1d1a8c9e2bffb54df50e2357627436, 482) {}
}

abstract contract CheckedScheduleFixture is CheckpointFixture {
    function loadCheckedHistory() internal {
        string memory json = cpVm.readFile("fixtures/r19/checked-schedule/history.json");
        replay = new CheckedScheduleReplay();
        loadSignedFrames(json);
    }

    function loadSignedFrames(string memory json) internal {
        historyJson = json;
        checkProfile(json, 43200000);
        uint64 endSlot = replay.lastSlot();
        require(cpVm.parseJsonUint(json, ".blockCount") == endSlot - 431);
        for (uint64 slot = 432; slot <= endSlot; ++slot) {
            string memory path = string.concat(".blocks[", cpVm.toString(slot - 432), "]");
            CheckpointReplay.Frame memory frame = readFrame(json, path);
            frame.txs = new CheckpointReplay.Transaction[](cpVm.parseJsonUint(json, string.concat(path, ".txCount")));
            for (uint256 i; i < frame.txs.length; ++i) {
                string memory t = string.concat(path, ".txs[", cpVm.toString(i), "].");
                frame.txs[i] = CheckpointReplay.Transaction({
                    id: cpVm.parseJsonBytes32(json, string.concat(t, "id")),
                    signatures: cpVm.parseJsonBytes(json, string.concat(t, "signatures")),
                    size: uint32(cpVm.parseJsonBytes(json, string.concat(t, "encoded")).length),
                    code: uint16(cpVm.parseJsonUint(json, string.concat(t, "code"))),
                    detail: uint32(cpVm.parseJsonUint(json, string.concat(t, "detail"))),
                    feePaid: uint128(cpVm.parseJsonUint(json, string.concat(t, "feePaid"))),
                    ruUsed: uint64(cpVm.parseJsonUint(json, string.concat(t, "ruUsed")))
                });
            }
            encodedFrames[slot] = abi.encode(frame);
        }
        replay.openRoster(20787, rosterAt(0));
        cpVm.warp((replay.START() + 431 * replay.SLOT()) / 1000 + 12);
    }

    function replayThroughSlot(uint64 through) internal {
        uint64 next = 432 + (replay.height() - 7);
        require(through <= replay.lastSlot() && through + 1 >= next);
        for (uint64 slot = next; slot <= through; ++slot) {
            if (slot == 456 || slot == 480) replay.openRoster(uint32(20769 + slot / 24), rosterAt((slot - 432) / 24));
            uint64 arrival = (replay.START() + replay.SLOT() * slot) / 1000 + 12;
            if (arrival > block.timestamp) cpVm.warp(arrival);
            replay.relay(frameAt(slot));
        }
    }

    function checkSignedHistory() internal {
        uint64 endSlot = replay.lastSlot();
        string memory json = historyJson;
        for (uint64 slot = 432; slot <= endSlot; ++slot) {
            replayThroughSlot(slot);
            string memory path = string.concat(".blocks[", cpVm.toString(slot - 432), "].");
            require(replay.height() == cpVm.parseJsonUint(json, string.concat(path, "height")), "height");
            require(replay.head() == cpVm.parseJsonBytes32(json, string.concat(path, "root")), "root");
            require(replay.bits() == cpVm.parseJsonUint(json, string.concat(path, "bits")), "bits");
            require(
                replay.previousWeight() == cpVm.parseJsonUint(json, string.concat(path, "prevTargetWeight")),
                "previous tally"
            );
            require(
                replay.currentWeight() == cpVm.parseJsonUint(json, string.concat(path, "currTargetWeight")),
                "current tally"
            );
            (uint64 epoch, bytes32 root) = replay.current();
            require(epoch == cpVm.parseJsonUint(json, string.concat(path, "justifiedEpoch")), "justified epoch");
            require(root == cpVm.parseJsonBytes32(json, string.concat(path, "justifiedRoot")), "justified root");
            (epoch, root) = replay.finalized();
            require(epoch == cpVm.parseJsonUint(json, string.concat(path, "finalizedEpoch")), "finalized epoch");
            require(root == cpVm.parseJsonBytes32(json, string.concat(path, "finalizedRoot")), "finalized root");
            if (slot < 440) {
                require(epoch == 0);
            } else {
                require(replay.latest(replay.NETWORK()) == root);
                (,, uint64 height, uint64 time,) = replay.checkpoint(root);
                require(height == epoch * 2 - 424 && time == (replay.START() + replay.SLOT() * epoch * 2) / 1000);
            }
        }
    }

    function checkScheduleEntries() internal view {
        checkSchedulePrefix(19, replay.SCHEDULE());
    }

    function checkSchedulePrefix(uint256 count, bytes32 expected) internal view {
        string memory json = historyJson;
        require(abi.decode(cpVm.parseJson(json, ".rules.scheduleFaults"), (string[])).length == 0);
        bytes32[] memory level = new bytes32[](count);
        for (uint256 i; i < count; ++i) {
            string memory path = string.concat(".rules.schedule[", cpVm.toString(i), "].");
            uint256 version = cpVm.parseJsonUint(json, string.concat(path, "version"));
            uint256 slot = cpVm.parseJsonUint(json, string.concat(path, "slot"));
            uint256 ms = cpVm.parseJsonUint(json, string.concat(path, "startMs"));
            bytes32 programs = cpVm.parseJsonBytes32(json, string.concat(path, "programIdsRoot"));
            bytes memory params = cpVm.parseJsonBytes(json, string.concat(path, "params"));
            bytes32 digest = keccak256(abi.encode(keccak256("6529.RuleParams.v1"), keccak256(params)));
            require(version == (i == 19 ? 19 : i + 1) && slot == i * 24 && ms == replay.START() + replay.SLOT() * slot);
            level[i] = keccak256(abi.encode(keccak256("6529.RuleSchedule.v2"), version, digest, slot, ms, programs));
        }
        for (uint256 n = count; n > 1; n = (n + 1) / 2) {
            for (uint256 j; j < n; j += 2) {
                level[j / 2] = j + 1 == n
                    ? level[j]
                    : keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), level[j], level[j + 1]));
            }
        }
        require(keccak256(abi.encode(keccak256("6529.RuleScheduleRoot.v2"), count, level[0])) == expected);
    }
}
