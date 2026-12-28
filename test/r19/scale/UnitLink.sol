// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {FinalizedState, IStateBridge} from "../state/IStateBridge.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {CheckpointBls} from "../CheckpointBls.sol";
import {CompactLink} from "../compact/CompactLink.sol";
import {UnitRoster} from "./UnitRoster.sol";
import {UnitVote} from "./UnitVote.sol";
import {UnitFactory} from "./UnitFactory.sol";
import {UnitOpenings} from "./UnitOpenings.sol";

/// A bounded, local test for three full native histories on the first day.
/// Only a dense suffix of single, prior-slot aggregates is supported. Every
/// key has weight one and is active. Anyone may supply any part of the work.
/// Cached roster and ballot results never advance the public checkpoint.
contract UnitLink is IStateBridge {
    error BadSetup();
    error BadProof();
    error BadDuty();
    error BadVote();
    error WrongFinality();

    struct Link {
        CompactLink.Point selected;
        CompactLink.Point parent;
        bytes[2] path;
        bytes[8] proofs;
        bytes[2] boundaries;
        NativeEvidence.Frame[9] frames;
        bytes[9] proposerKeys;
        bytes priorDuty;
    }

    struct Cursor {
        Ffg.State state;
        bytes32 tip;
        bytes32 mix;
        bytes32 target;
        uint64 timely;
    }

    bytes32 private constant FACTORY = 0xf8f4a3f2cb380309c3c1312e7eae10a39ebc146c7b1c2fc5a774b8e50873eb60;
    bytes32 private constant READER = 0x65324e756e31306b92521ed211079ee1896b08ca0d321f469fe9681af49f1fe4;
    uint64 private constant FIRST = 20746 * 86400000;
    bytes32 public immutable bootstrap;
    bytes32 public immutable network;
    bytes32 public immutable schedule;
    bytes32 public immutable rosterRoot;
    uint32 public immutable size;
    UnitRoster public immutable roster;
    UnitVote public immutable votes;
    NativeEvidence public immutable verifier;
    UnitOpenings public immutable openings;
    FinalizedState private accepted;

    event Supported(bytes32 indexed target, uint64 atBoundary, uint64 afterBoundary);

    constructor(CompactLink.Start memory start, UnitFactory factory, UnitOpenings helper) {
        if (block.chainid != 31337 || address(factory).codehash != FACTORY || address(helper).codehash != READER) {
            revert BadSetup();
        }
        bytes32 origin = keccak256(abi.encode(start));
        if (origin == 0x9e3320e83908ce4f858812d9a7d3f3950bbe16c9013f28bd549f76becbe059c2) size = 1000;
        else if (origin == 0x2d4ad81b12c7f55ef92cbafff0248aa848b50d111a3f62ae0c4a195fa9fe803a) size = 11781;
        else if (origin == 0x58f807b49e75f31c3e1dcab63afffa531eabe37bcb84b4b9881c2928d6ee943c) size = 13796;
        else revert BadSetup();
        network = start.state.networkId;
        rosterRoot = start.state.rosterRoot;
        schedule = start.schedule[0];
        openings = helper;
        verifier = new NativeEvidence();
        if (verifier.anchor(start.header, start.state) != start.root) revert BadSetup();
        (roster, votes) = factory.fresh(network, rosterRoot, size);
        bootstrap = keccak256(abi.encode(keccak256("6529.UnitLink.v1"), origin, FACTORY, READER));
        accepted = _record(start.state, start.root, 0);
    }

    function latest() external view returns (FinalizedState memory) {
        return accepted;
    }

    function _fields(StateFields memory s, uint64 slot) private view {
        if (
            s.networkId != network || s.epoch != slot / 8 || s.height != slot || s.nativeTime != FIRST + slot * 30000
                || s.ruleVersion != 1 || s.ruleScheduleRoot != schedule || s.rosterRoot != rosterRoot
                || s.nextRosterRoot != 0 || s.nextRosterHeight != 0
        ) revert BadProof();
    }

    function _record(StateFields memory s, bytes32 root, uint64 slot) private view returns (FinalizedState memory) {
        _fields(s, slot);
        return FinalizedState(
            network,
            root,
            StateV2.hash(s),
            s.epoch,
            slot,
            s.height,
            s.nativeTime,
            1,
            schedule,
            rosterRoot,
            keccak256(abi.encode(bootstrap, rosterRoot, s.nextRosterRoot, s.nextRosterHeight, schedule)),
            1
        );
    }

    function _point(CompactLink.Point calldata p, uint64 slot) private view returns (FinalizedState memory) {
        bytes32 root =
            keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), StateV2.hash(p.state), p.fieldsHash));
        return _record(p.state, root, slot);
    }

    function _primary(uint64 slot, bytes32 mix, bytes calldata key) private view returns (bytes memory) {
        uint256 draw = uint256(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, slot, mix)));
        // draw % size is below 13,796.
        // forge-lint: disable-next-line(unsafe-typecast)
        bytes32 id = roster.key(uint32(draw % size));
        if (key.length != 144 || id != keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(key[:48])))) {
            revert BadDuty();
        }
        return CheckpointBls.key(key[:48], key[48:]);
    }

    function _before(bytes calldata order, bytes memory seen, bytes32 seed) private view {
        // The parent predates inclusion of the last duty of epoch 7.
        // This profile refuses a nonempty intersection, even for a key with
        // count zero. The actual vote processor can handle a wider set.
        if (keccak256(order) != roster.indices(63, seed)) revert BadVote();
        for (uint256 i; i < order.length; i += 2) {
            uint256 index = uint16(bytes2(order[i:]));
            if ((uint8(seen[index / 8]) >> (index % 8)) & 1 != 0) revert BadVote();
        }
    }

    function _step(Cursor memory w, uint64 e, bytes32 previous, bytes32 current) private view {
        Ffg.Weights memory day = Ffg.Weights(size, size, 0, true);
        if (e == 8) {
            w.timely = w.state.currentWeight;
            if (!Ffg.justified(w.timely, day)) revert WrongFinality();
        }
        w.state = Ffg.step(w.state, e, previous, current, day, day);
        Ffg.retain(w.state, Ffg.retentionFloor(e + 1, 2, 0));
    }

    function _include(Cursor memory w, bytes memory item, bytes32 seed, uint64 slot, bytes32 target, bytes32 head)
        private
        view
    {
        uint64 n = votes.checked(seed, item);
        // checked authenticates this exact encoding, its non-empty committee
        // layout, roster, slot, target epoch, count multiplicities and signature.
        uint64 duty;
        bytes32 parent;
        uint64 sourceEpoch;
        bytes32 source;
        bytes32 voteTarget;
        assembly ("memory-safe") {
            duty := shr(192, mload(add(item, 32)))
            parent := mload(add(item, 40))
            sourceEpoch := shr(192, mload(add(item, 72)))
            source := mload(add(item, 80))
            voteTarget := mload(add(item, 120))
        }
        // A permutation assigns each key one duty per epoch. One full
        // aggregate per consecutive slot prevents repeated inclusion.
        if (
            duty + 1 != slot || head != parent || voteTarget != target || n == 0
                || !Ffg.count(w.state, slot / 8, duty / 8, Ffg.Point(sourceEpoch, source), n)
        ) revert BadVote();
    }

    function _frame(
        Cursor memory w,
        NativeEvidence.Frame calldata f,
        bytes calldata proposer,
        uint64 slot,
        UnitOpenings.Base memory b
    ) private view {
        _fields(f.state, slot);
        if (
            f.signedBlock.length < 422 || uint64(bytes8(f.signedBlock[44:])) != slot
                || keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(proposer[:48])))
                    != bytes32(f.signedBlock[92:124]) || f.votePoints.length != 1 || f.votePoints[0].length != 0
        ) revert BadDuty();
        bytes32 head = w.tip;
        bytes[] memory items;
        (w.tip, w.mix, items) = verifier.blockEvidence(f, head, w.mix, _primary(slot, b.seeds[slot / 8 - 7], proposer));
        if (items.length != 1) revert BadVote();
        if (slot == 64) w.target = w.tip;
        _include(w, items[0], b.seeds[(slot - 1) / 8 - 7], slot, slot == 64 ? b.previous : w.target, head);
    }

    function advance(bytes calldata evidence) external returns (FinalizedState memory result) {
        (bool ok, bytes memory reply) = address(this).call(bytes.concat(this.verify.selector, evidence));
        if (!ok) assembly ("memory-safe") { revert(add(reply, 32), mload(reply)) }
        return abi.decode(reply, (FinalizedState));
    }

    function verify(Link calldata link) external returns (FinalizedState memory e) {
        if (msg.sender != address(this) || block.chainid != 31337 || accepted.height != 0 || !roster.complete()) {
            revert BadProof();
        }
        e = _point(link.selected, 48);
        FinalizedState memory p = _point(link.parent, 63);
        UnitOpenings.Base memory b =
            openings.base(accepted, e, link.selected.state, p, link.parent.state, link.path, link.proofs, size);
        _before(link.priorDuty, b.seen, b.seeds[0]);
        Cursor memory w;
        w.state = b.ffg;
        w.tip = p.blockRoot;
        w.mix = b.seeds[2];
        _step(w, 7, e.blockRoot, b.previous);
        if (w.state.finalized.epoch != 6 || w.state.finalized.root != e.blockRoot) revert WrongFinality();
        for (uint64 i; i < 9; ++i) {
            if (i == 8) _step(w, 8, b.previous, w.target);
            _frame(w, link.frames[i], link.proposerKeys[i], 64 + i, b);
            if (i == 0 || i == 8) openings.realized(w.tip, link.boundaries[i / 8], w.state);
        }
        if (w.state.current.epoch != 8 || w.state.current.root != w.target) revert WrongFinality();
        emit Supported(w.target, w.timely, w.state.previousWeight);
        accepted = e;
        emit Advanced(e.blockRoot, e.height, e.stateRoot, e.nativeTimeMs);
    }
}
