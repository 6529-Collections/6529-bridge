// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../src/StateV2.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {NativeFfg as Ffg} from "../../test/r19/native/NativeFfg.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {NativeHistory} from "../../test/r19/state/NativeHistory.sol";

/// Only the surrounding signed replay can authorize the result of an opening.
contract ShortProofs {
    error BadOpening();

    struct Point {
        StateFields fields;
        bytes32 fieldsHash;
    }

    struct Carry {
        Ffg.State s;
        bytes32 e;
        bytes32 d;
        bytes32 t;
        bytes32 tip;
        bytes32 next;
        bytes32 mix;
        bytes32 seed34;
        bytes32 seed35;
        bytes32 seed36;
        uint256[4] bits33;
        uint256[4] bits34;
        uint256[4] bits35;
    }

    function _point(Point calldata p, uint64 height, bytes32 network, bytes32 schedule, bytes32 roster)
        private pure returns (FinalizedState memory r)
    {
        StateFields calldata f = p.fields;
        if (p.fieldsHash == 0 || f.networkId != network || f.ruleVersion != 1 || f.ruleScheduleRoot != schedule
            || f.nativeTime != 20746 * 86400000 + 300000 * height || f.epoch != height / 8 || f.height != height
            || f.rosterRoot != roster || f.nextRosterHeight != 288 || f.nextRosterRoot == 0) revert BadOpening();
        r.stateRoot = StateV2.hash(f);
        r.blockRoot = keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), r.stateRoot, p.fieldsHash));
        r.network = network;
        r.epoch = f.epoch;
        r.slot = r.height = height;
        r.nativeTimeMs = f.nativeTime;
        r.rule = f.ruleVersion;
        r.scheduleRoot = schedule;
        r.rosterRoot = roster;
    }

    function _get(bytes32 root, uint16 family, uint64 epoch, bytes calldata proof)
        private pure returns (bytes32 value)
    {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(family, epoch), proof);
        if (v.length != 36 || bytes4(v) != bytes4(abi.encodePacked(family, uint16(1)))) revert BadOpening();
        value = bytes32(v[4:]);
        if (value == 0) revert BadOpening();
    }

    function _bits(bytes32 root, uint64 epoch, bytes calldata proof) private pure returns (uint256[4] memory words) {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(uint16(0x0c19), epoch), proof);
        if (v.length != 133 || bytes8(v) != 0x0c1900010000007d) revert BadOpening();
        for (uint256 i; i < 125; ++i) words[i / 32] |= uint256(uint8(v[8 + i])) << (8 * (i % 32));
    }

    function _ffg(bytes32 root, bytes calldata proof) private pure returns (Ffg.State memory s) {
        bytes calldata v = StateProof.verify(root, hex"0c1a", proof);
        if (v.length != 149 || bytes4(v) != 0x0c1a0001 || uint8(v[4]) >= 16) revert BadOpening();
        s.bits = uint8(v[4]);
        s.previous = Ffg.Point(uint64(bytes8(v[5:])), bytes32(v[13:]));
        s.current = Ffg.Point(uint64(bytes8(v[45:])), bytes32(v[53:]));
        s.finalized = Ffg.Point(uint64(bytes8(v[85:])), bytes32(v[93:]));
        s.previousWeight = uint64(bytes8(v[125:]));
        s.currentWeight = uint64(bytes8(v[133:]));
        s.oldestEpoch = uint64(bytes8(v[141:]));
    }

    function prior(
        Point[2] calldata points, bytes[11] calldata paths, bytes32 genesis,
        bytes32 network, bytes32 schedule, bytes32 roster, bytes calldata active
    ) external pure returns (Carry memory w) {
        FinalizedState memory e = _point(points[0], 264, network, schedule, roster);
        FinalizedState memory p = _point(points[1], 279, network, schedule, roster);
        w.e = e.blockRoot;
        w.tip = p.blockRoot;
        w.next = points[0].fields.nextRosterRoot;
        if (points[1].fields.nextRosterRoot != w.next || active.length != 8000) revert BadOpening();
        w.s = _ffg(w.tip, paths[0]);
        w.bits33 = _bits(w.tip, 33, paths[1]);
        w.bits34 = _bits(w.tip, 34, paths[2]);
        w.seed34 = _get(w.tip, 0x0c11, 32, paths[3]);
        w.seed35 = _get(w.tip, 0x0c11, 33, paths[4]);
        w.seed36 = w.mix = _get(w.tip, 0x0c11, 34, paths[5]);
        if (w.s.current.epoch != 33 || w.s.current.root != w.e || w.s.oldestEpoch != 33 || (w.s.bits & 1) == 0
            || w.s.finalized.epoch >= 33 || _get(w.tip, 0x0c18, 33, paths[6]) != w.e) revert BadOpening();
        w.d = _get(w.tip, 0x0c18, 34, paths[7]);

        // The caller authenticates P with T's signed parent and independent support for T.
        FinalizedState memory ancestor;
        ancestor.network = network;
        ancestor.blockRoot = genesis;
        if (!NativeHistory.verify(ancestor, e, points[0].fields, paths[8])
            || !NativeHistory.verify(e, p, points[1].fields, paths[9])) revert BadOpening();
        ancestor.height = 272;
        ancestor.blockRoot = w.d;
        if (!NativeHistory.verify(ancestor, p, points[1].fields, paths[10])) revert BadOpening();

        uint64 prev;
        uint64 current;
        for (uint256 i; i < 1000; ++i) {
            uint64 weight = uint64(bytes8(active[8 * i:]));
            if ((w.bits33[i / 256] >> (i % 256)) & 1 != 0) prev += weight;
            if ((w.bits34[i / 256] >> (i % 256)) & 1 != 0) current += weight;
        }
        if (prev != w.s.previousWeight || current != w.s.currentWeight) revert BadOpening();
    }

    function realized(bytes32 root, Ffg.State calldata s, bytes calldata proof) external pure {
        if (keccak256(StateProof.verify(root, hex"0c1a", proof)) != keccak256(Ffg.encode(s))) revert BadOpening();
    }

    function ending(bytes32 root, Carry calldata w, bytes[3] calldata proofs) external pure {
        if (w.tip != root || keccak256(StateProof.verify(root, hex"0c1a", proofs[0])) != keccak256(Ffg.encode(w.s))
             || keccak256(abi.encode(_bits(root,34,proofs[1]))) != keccak256(abi.encode(w.bits34))
             || keccak256(abi.encode(_bits(root,35,proofs[2]))) != keccak256(abi.encode(w.bits35))) revert BadOpening();
    }
}
