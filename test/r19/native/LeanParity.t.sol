// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeFfg as F} from "./NativeFfg.sol";

interface LeanFixtureVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
}

/// Lean finality v4 via validator 4a1921b4 and tools/r19/ffg_lean.py.
/// Roster fixes and active flags are inputs to NativeFfg. The generator
/// checks the 13 roster-only cases. No signatures or block proofs are involved.
contract LeanParityTest {
    LeanFixtureVm private constant vm = LeanFixtureVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    struct Threshold {
        uint64 counted;
        uint64 active;
        uint64 weight;
        bool expected;
    }

    struct Vote {
        uint64 blockEpoch;
        uint64 voteEpoch;
        F.Point source;
        uint64 weight;
    }

    struct Count {
        F.State prior;
        Vote vote;
        uint8 kind;
        F.State expected;
    }

    struct Gap {
        uint64 slotsPerEpoch;
        uint64 parent;
        uint64 slot;
        uint64 floor;
        uint64[] written;
    }

    struct Step {
        uint64 entering;
        uint16 inclusion;
        bytes32 previousRoot;
        bytes32 currentRoot;
        F.Weights previousDay;
        F.Weights currentDay;
    }

    struct Epoch {
        string id;
        F.State prior;
        Step input;
        F.State expected;
        bytes justified;
        bytes rules;
    }

    struct Round {
        Vote[] votes;
        Step input;
    }

    struct Run {
        string id;
        Round[] rounds;
        F.State expected;
        bytes justified;
    }

    function load()
        private
        view
        returns (Threshold[] memory, Count[] memory, Gap[] memory, Epoch[] memory, Run[] memory)
    {
        bytes memory data = vm.readFileBinary("fixtures/r19/native/lean-finality.abi");
        require(sha256(data) == 0x9b0c6d9064f11d05e7704ace465d364ec3ba9d37cb67d1893d7c5b08c3f0a475);
        return abi.decode(data, (Threshold[], Count[], Gap[], Epoch[], Run[]));
    }

    function equal(F.State memory got, F.State memory expected) private pure returns (bool) {
        return keccak256(abi.encode(got)) == keccak256(abi.encode(expected));
    }

    function testLeanThresholds() public view {
        (Threshold[] memory cases,,,,) = load();
        require(cases.length == 33);
        for (uint256 i; i < cases.length; ++i) {
            Threshold memory t = cases[i];
            // The model gives W minus F directly.
            require(F.justified(t.weight, F.Weights(t.counted, t.active, 0, true)) == t.expected);
        }
    }

    function includeVote(F.State memory state, Vote memory vote) private pure returns (bool) {
        return F.count(state, vote.blockEpoch, vote.voteEpoch, vote.source, vote.weight);
    }

    function testLeanFirstInclusionCounts() public view {
        (, Count[] memory cases,,,) = load();
        require(cases.length == 8);
        for (uint256 i; i < cases.length; ++i) {
            Count memory c = cases[i];
            F.State memory s = F.copy(c.prior);
            bool counted = includeVote(s, c.vote);
            uint8 kind = !counted ? 0 : s.previousWeight != c.prior.previousWeight ? 1 : 2;
            require(kind == c.kind && equal(s, c.expected));
        }
    }

    // These vectors use 2 or 32 slots per epoch. Only the epoch number and
    // whether an endpoint is exactly its first slot affect the written set.
    // Preserve those two facts when mapping each endpoint to eight slots.
    function mapSlot(uint64 slot, uint64 size) private pure returns (uint64) {
        return (slot / size) * 8 + (slot % size == 0 ? 0 : 1);
    }

    function testLeanCheckpointWritesMappedToEightSlots() public view {
        (,, Gap[] memory cases,,) = load();
        require(cases.length == 7);
        for (uint256 i; i < cases.length; ++i) {
            Gap memory g = cases[i];
            F.Ranges memory r =
                F.slotEpochs(mapSlot(g.parent, g.slotsPerEpoch), mapSlot(g.slot, g.slotsPerEpoch), g.floor);
            require(r.endWritten - r.firstWritten == g.written.length);
            for (uint256 j; j < g.written.length; ++j) {
                require(r.firstWritten + j == g.written[j]);
            }
        }
    }

    function transition(F.State memory s, Step memory t) private pure returns (F.State memory n, bytes memory list) {
        uint64 e = t.entering - 1;
        n = F.step(s, e, t.previousRoot, t.currentRoot, t.previousDay, t.currentDay);
        // The Lean lane uses the original retention rule without a proposer window.
        F.retain(n, F.retentionFloor(t.entering, t.inclusion, 0));
        if (e >= 2) {
            if (F.justified(s.previousWeight, t.previousDay)) list = abi.encodePacked(e - 1, s.previousWeight);
            if (F.justified(s.currentWeight, t.currentDay)) list = abi.encodePacked(list, e, s.currentWeight);
        }
    }

    function testLeanEpochStatesAndJustifications() public view {
        (,,, Epoch[] memory cases,) = load();
        require(cases.length == 12);
        for (uint256 i; i < cases.length; ++i) {
            Epoch memory c = cases[i];
            (F.State memory next, bytes memory list) = transition(c.prior, c.input);
            require(equal(next, c.expected) && keccak256(list) == keccak256(c.justified), c.id);
        }
    }

    function find(Epoch[] memory cases, string memory name) private pure returns (Epoch memory) {
        for (uint256 i; i < cases.length; ++i) {
            if (keccak256(bytes(cases[i].id)) == keccak256(bytes(name))) return cases[i];
        }
        revert(name);
    }

    function testLeanRosterPresenceAndFloor() public view {
        (,,, Epoch[] memory cases,) = load();
        Epoch memory c = find(cases, "epoch/epoch-2-from-the-anchor");
        require(!c.input.previousDay.present && c.input.currentDay.present && c.prior.previousWeight == 601);
        (F.State memory n,) = transition(c.prior, c.input);
        require(n.bits == 1 && equal(n, c.expected));

        // Despite the case name both rosters are supplied. Checkpoint 8
        // is absent, so the model reads its root as zero. The supplied
        // weights are test inputs, not evidence of valid vote inclusion.
        c = find(cases, "epoch/missing-roster");
        require(c.input.previousDay.present && c.input.currentDay.present && c.input.currentRoot == 0);
        (n,) = transition(c.prior, c.input);
        require(n.bits == 3 && n.current.epoch == 8 && n.current.root == 0 && equal(n, c.expected));

        c = find(cases, "epoch/floor-roster");
        require(c.prior.currentWeight == 401 && !F.justified(400, c.input.currentDay));
        (n,) = transition(c.prior, c.input);
        require(n.bits == 1 && equal(n, c.expected));
    }

    function testLeanRuleThreeSupersedesRuleOne() public view {
        (,,, Epoch[] memory cases,) = load();
        Epoch memory c = find(cases, "epoch/rules-1-and-3");
        require(keccak256(c.rules) == keccak256(hex"0103"));
        // Remove the low bit by withholding the current target. Rule 1
        // alone finalizes the old previous checkpoint at epoch 3.
        F.State memory previousOnly = F.copy(c.prior);
        previousOnly.currentWeight = 0;
        (F.State memory first,) = transition(previousOnly, c.input);
        require(first.bits == 14 && first.finalized.epoch == 3 && first.finalized.root == c.prior.previous.root);
        // Restore the exact vector. Rule 3 wins at epoch 4.
        (F.State memory both,) = transition(c.prior, c.input);
        require(both.bits == 15 && both.finalized.epoch == 4 && both.finalized.root == c.prior.current.root);
        require(equal(both, c.expected));
    }

    function testLeanRunsFromAnchor() public view {
        (,,,, Run[] memory cases) = load();
        require(cases.length == 10);
        for (uint256 i; i < cases.length; ++i) {
            Run memory c = cases[i];
            F.State memory state;
            bytes memory justified;
            for (uint256 j; j < c.rounds.length; ++j) {
                Round memory r = c.rounds[j];
                for (uint256 k; k < r.votes.length; ++k) {
                    includeVote(state, r.votes[k]);
                }
                bytes memory list;
                (state, list) = transition(state, r.input);
                justified = bytes.concat(justified, list);
            }
            require(equal(state, c.expected) && keccak256(justified) == keccak256(c.justified), c.id);
        }
    }
}
