// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../src/StateV2.sol";
import {NativeFfg as Ffg} from "../../test/r19/native/NativeFfg.sol";
import {NativeHistory} from "../../test/r19/state/NativeHistory.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {BlsWindow} from "../../test/r19/shs/BlsWindow.sol";
import {TrialDuties} from "../../test/r19/shs/TrialDuties.sol";
import {NativeDuty} from "../../test/r19/shs/NativeDuty.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {TrialHistory} from "../../test/r19/shs/TrialHistory.sol";
import {ShsOpenings} from "../../test/r19/shs/ShsOpenings.sol";

/// @notice Read-only public input derivation for the registered 02b experiment.
/// @dev No entry point checks a signature or proof of execution. The
/// descriptor and detached proposal hash still require the exact guest.
/// No returned root or weight is an authenticated checkpoint.
contract SmallDescriptor {
    error BadSetup();
    error BadFrame();
    error BadHistory();
    error BadOpening();
    error BadVote();
    error BadTransition();

    bytes32 private constant PLAN = 0xb9891ee461c245c3ba9fbdef314d033cfae84022c4b6dc14bc67c6f7bdcd87c9;
    bytes32 private constant AUTH = 0x655e27ed2fd4c153c699db0d2d9c859a2e1d9ebdb006557b6d13fd61e40507b7;
    bytes32 private constant HEAD = 0x33f63820141d0da556b2e48a998e04753891f7349d562844e3ca3c71588c1a1c;
    bytes32 private constant MANIFEST = 0x2cdb6f603a1648abd92dd3285b197933aee1882f47597e6725558f045a3b9371;
    bytes32 private constant DOMAIN = keccak256("6529.Pilot.DescriptorFrames.v1");
    bytes32 private constant INDEXED = keccak256("6529.Pilot.IndexedLeanXmssBatch.v1");
    uint32 private constant DAY = 20747;

    BlsWindow private immutable prefix;
    ShsOpenings private immutable openings;
    bytes32 private immutable network;
    bytes32 private immutable roster;
    bytes32 private immutable schedule;
    bytes32 private immutable config;
    bytes32 private immutable grant;
    NativeDuty.Grant[] private keys;
    bytes32[] private heads;

    struct Header {
        uint32 proposer;
        bytes32 opening;
        bytes32 descriptor;
        bytes32 detached;
    }

    struct Compact {
        Header header;
        bytes32 stateHash;
    }

    struct Frame {
        Header header;
        StateFields state;
        bytes finality;
    }

    struct Evidence {
        Wire.Prior selected;
        Wire.Prior parent;
        bytes32 middle;
        bytes[4] paths;
        bytes[] proofs;
        bytes32[] peaks;
        Frame[9] frames;
    }

    struct Branch {
        bytes32 parent;
        bytes32 middle;
        bytes32 drawSeed;
        bytes32 mix;
    }

    struct Work {
        Branch branch;
        bytes32 nextSeed;
        bytes32 target;
        Ffg.State ffg;
        Ffg.Weights totals;
        TrialHistory.Frontier history;
        uint32 seen;
    }

    struct Record {
        uint64 slot;
        uint32 count;
        bytes32 context;
        bytes32 descriptor;
        bytes32 detached;
        bytes32 indexedDigest;
    }

    struct Projection {
        bytes32 publicInput;
        bytes32 selected;
        bytes32 target;
        bytes32 terminal;
        uint64 support;
        uint64 endorsing;
        uint64 afterCarry;
        bytes32 lastFinalized;
    }

    /// The rehearsal pins the original TrialDuties and BlsWindow code and
    /// constructor inputs independently. Require registered mode exclusively.
    constructor(TrialDuties duties, NativeDuty.Day memory day, bytes32[] memory promises) {
        BlsWindow p = duties.prefix();
        (bytes32 a, uint64 e, uint64 s, uint64 height, uint32 rule,) = p.latest();
        if (
            block.chainid != 31337 || p.plan() != PLAN || p.head() != HEAD || p.grantPin() != 0 || p.slot() != 287
                || p.height() != 287 || a != AUTH || e != 33 || s != 264 || height != 264 || rule != 1
                || duties.manifest() != MANIFEST || day.day != DAY || day.rosterRoot != p.authorized(DAY)
                || day.rosterRoot != duties.roster() || promises.length != 6 || day.grants.length != 6
                || duties.network() != p.network()
        ) revert BadSetup();
        bytes32 cfg = NativeDuty.configPin(p.config());
        bytes32 g = NativeDuty.grantPin(cfg, day);
        bytes32 opening = keccak256(abi.encode(keccak256("6529.TrialOpenings.v1"), g, 36, 8, promises));
        if (
            cfg != p.configPin()
                || keccak256(abi.encode(keccak256("6529.TrialManifest.v1"), cfg, g, opening, HEAD, 1)) != MANIFEST
        ) {
            revert BadSetup();
        }
        bytes32[] memory ids = p.ids(DAY);
        if (ids.length != 6) revert BadSetup();
        for (uint256 i; i < 6; ++i) {
            NativeDuty.Grant memory row = day.grants[i];
            if (row.keyId != ids[i] || row.firstSlot != 288 || row.slotCount != 64 || promises[i] == 0) {
                revert BadSetup();
            }
            keys.push(row);
            heads.push(promises[i]);
        }
        prefix = p;
        openings = new ShsOpenings();
        network = p.network();
        roster = day.rosterRoot;
        schedule = p.schedule(1);
        config = cfg;
        grant = g;
    }

    /// Only the typed digest calculation, starting from untrusted public
    /// header commitments, mix and checkpoint inputs. Use project to also
    /// derive the starting values and compare native history and records.
    function prepare(Branch calldata base, Compact[9] calldata frames) external view returns (bytes32) {
        return _digest(_compact(base, frames));
    }

    function inspect(Branch calldata base, Compact[9] calldata frames) external view returns (Record[9] memory) {
        return _compact(base, frames);
    }

    function _compact(Branch calldata base, Compact[9] calldata frames) private view returns (Record[9] memory rows) {
        if (msg.data.length != 4 + (4 + 9 * 5) * 32) revert BadFrame();
        Work memory w;
        w.branch = base;
        w.nextSeed = base.mix;
        for (uint64 i; i < 9; ++i) {
            (rows[i],,) = _frame(w, 312 + i, frames[i].header, frames[i].stateHash);
        }
    }

    function _digest(Record[9] memory rows) private pure returns (bytes32) {
        return keccak256(abi.encode(DOMAIN, 9, rows));
    }

    // The batch format places the root before the other half of the key.
    function _claim(uint32 index, uint8 role, uint64 slot, bytes32 digest) private view returns (bytes memory) {
        NativeDuty.Grant storage row = keys[index];
        if (slot < row.firstSlot || slot - row.firstSlot >= row.slotCount) revert BadFrame();
        // The enrolled range has only 64 slots.
        uint32 leaf = uint32(slot - row.firstSlot);
        bytes memory pk = row.keys[role - 1];
        if (pk.length != 40) revert BadFrame();
        bytes20 root;
        // Read at byte 20 after the length. The entire word fits the padded allocation.
        assembly ("memory-safe") { root := mload(add(pk, 52)) }
        bytes memory message = NativeDuty.message(config, grant, role, slot, row.keyId, leaf, digest);
        return abi.encodePacked(root, bytes20(pk), message, leaf, bytes12(0));
    }

    function _section(uint16 kind, bytes memory item) private pure returns (bytes32) {
        bytes32 leaf = keccak256(abi.encode(keccak256("6529.BodyItem.v1"), kind, keccak256(item)));
        bytes32 section = keccak256(abi.encode(keccak256("6529.BodySection.v1"), 1, leaf));
        return keccak256(abi.encode(keccak256("6529.BodySectionLeaf.v1"), kind, section));
    }

    function _body(Work memory w, uint64 slot, bytes memory context)
        private
        view
        returns (bytes32 body, uint32 voter, bytes memory claim)
    {
        bytes32 top = _section(1, context);
        // The sole missing duty is s311. Every later due vote is included
        // immediately. The s319 duty uses epoch 39's seed even inside s320.
        uint64 duty = slot - 1;
        if (slot > 312) {
            uint32[] memory due = prefix.committeeAt(duty, w.branch.drawSeed);
            if (due.length > 1) revert BadVote();
            if (due.length == 1) {
                uint32 ix = due[0];
                if (ix >= 6 || w.target == 0) revert BadVote();
                voter = ix + 1;
                bytes memory item = abi.encodePacked(
                    bytes4("SHV1"), ix, duty, w.branch.parent, uint64(38), w.branch.middle, uint64(39), w.target, roster
                );
                top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), top, _section(3, item)));
                bytes32 vote = keccak256(
                    abi.encode(
                        keccak256("6529.ChainVote.v1"),
                        network,
                        duty,
                        w.branch.parent,
                        38,
                        w.branch.middle,
                        39,
                        w.target,
                        roster
                    )
                );
                claim = _claim(ix, 1, duty, vote);
            }
        }
        body = keccak256(abi.encode(keccak256("6529.BodyRoot.v1"), voter == 0 ? 1 : 2, top));
    }

    function _root(
        uint64 slot,
        Header calldata f,
        bytes32 parent,
        bytes32 id,
        bytes32 body,
        bytes32 stateHash,
        bool voting
    ) private view returns (bytes32) {
        bytes32 reveal = keccak256(abi.encodePacked(f.opening, f.descriptor, MANIFEST));
        bytes32 empty = keccak256(abi.encode(keccak256("6529.TxResults.v1"), 0, bytes32(0)));
        bytes32 lanes = keccak256(
            abi.encodePacked(
                uint32(2), uint8(1), uint64(0), uint128(0x9184e72a0000), uint8(2), uint64(0), uint128(0x174876e8000)
            )
        );
        bytes32 fields = keccak256(
            abi.encode(
                keccak256("6529.BlockHeaderFields.v1"),
                network,
                2,
                slot,
                slot,
                parent,
                id,
                reveal,
                body,
                empty,
                voting ? 316 : 146,
                1,
                lanes
            )
        );
        return keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), 1, stateHash, fields));
    }

    function _frame(Work memory w, uint64 slot, Header calldata f, bytes32 stateHash)
        private
        view
        returns (Record memory r, bytes memory context, uint32 voter)
    {
        if (f.proposer >= 6 || f.opening == 0 || f.descriptor == 0 || f.detached == 0 || stateHash == 0) {
            revert BadFrame();
        }
        Branch memory b = w.branch;
        bytes32 id = prefix.proposerAt(slot, slot == 320 ? w.nextSeed : b.drawSeed, f.proposer);
        if (id != keys[f.proposer].keyId) revert BadFrame();
        bytes32 h = f.opening;
        for (uint64 e = 36; e <= slot / 8; ++e) {
            h = keccak256(abi.encodePacked(h));
        }
        if (h != heads[f.proposer]) revert BadOpening();
        b.mix =
            keccak256(abi.encode(keccak256("6529.ChainRandaoMix.v1"), b.mix, keccak256(abi.encodePacked(f.opening))));
        context = abi.encodePacked(
            slot, uint64(20746 * 86400000 + slot * 300000), uint64(slot / 8), DAY, uint32(2), b.parent, id, b.mix
        );
        bytes32 body;
        bytes memory vote;
        (body, voter, vote) = _body(w, slot, context);
        r.slot = slot;
        r.count = voter == 0 ? 1 : 2;
        r.context =
            keccak256(abi.encode(keccak256("6529.TrialSidecarContext.v1"), MANIFEST, b.parent, slot, f.proposer, body));
        r.descriptor = f.descriptor;
        r.detached = f.detached;
        b.parent = _root(slot, f, b.parent, id, body, stateHash, voter != 0);
        if (slot == 312) w.target = b.parent;
        bytes32 proposal = keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), network, slot, b.parent));
        bytes32 randao = keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), network, slot / 8));
        r.indexedDigest = keccak256(
            bytes.concat(
                abi.encode(INDEXED, r.count + 1),
                _claim(f.proposer, 2, slot, proposal),
                _claim(f.proposer, 3, slot, randao),
                vote
            )
        );
    }

    function _fields(StateFields calldata f, uint64 slot) private view {
        if (
            f.height != slot || f.epoch != slot / 8 || f.networkId != network || f.ruleVersion != 2
                || f.nativeTime != 20746 * 86400000 + slot * 300000 || f.ruleScheduleRoot != schedule
                || f.rosterRoot != roster || f.nextRosterHeight != 0 || f.nextRosterRoot != 0
        ) revert BadFrame();
    }

    function _point(Wire.Prior calldata p, uint64 slot) private view returns (FinalizedState memory end) {
        _fields(p.state, slot);
        if (p.fieldsHash == 0) revert BadHistory();
        end.network = network;
        end.blockRoot = Wire.blockRoot(p.state, p.fieldsHash);
        end.stateRoot = StateV2.hash(p.state);
        end.epoch = slot / 8;
        end.height = slot;
        end.nativeTimeMs = p.state.nativeTime;
        end.rule = 2;
        end.rosterRoot = roster;
        end.scheduleRoot = schedule;
    }

    function _ancestor(
        bytes32 root,
        uint64 height,
        FinalizedState memory end,
        StateFields calldata f,
        bytes calldata path
    ) private view {
        FinalizedState memory a;
        a.network = network;
        a.height = height;
        a.blockRoot = root;
        if (root == 0 || !NativeHistory.verify(a, end, f, path)) revert BadHistory();
    }

    function _weight(uint32 bits) private view returns (uint64 sum) {
        for (uint32 i; i < 6; ++i) {
            if (bits & (uint32(1) << i) != 0) sum += prefix.activeWeight(DAY, i);
        }
    }

    function _base(Evidence calldata link, FinalizedState memory selected) private view returns (Work memory w) {
        FinalizedState memory parent = _point(link.parent, 311);
        _ancestor(AUTH, 264, selected, link.selected.state, link.paths[0]);
        _ancestor(HEAD, 287, selected, link.selected.state, link.paths[1]);
        _ancestor(selected.blockRoot, 296, parent, link.parent.state, link.paths[2]);
        _ancestor(link.middle, 304, parent, link.parent.state, link.paths[3]);
        ShsOpenings.Base memory base = openings.base(parent.blockRoot, 37, link.proofs);
        // Check the actual assigned absence on this profile against the
        // opened epoch-38 participation, before rotating to epoch 39.
        uint32[] memory missing = prefix.committeeAt(311, base.previousSeed);
        if (missing.length != 1 || missing[0] != 5 || base.prior != 63 || base.seen != 31) revert BadVote();
        w.ffg = base.ffg;
        w.totals = prefix.weights(DAY);
        if (
            w.ffg.current.epoch != 37 || w.ffg.current.root != selected.blockRoot || w.ffg.finalized.epoch >= 37
                || w.ffg.oldestEpoch != 37 || (w.ffg.bits & 1) == 0 || w.ffg.previousWeight != _weight(base.prior)
                || w.ffg.currentWeight != _weight(base.seen) || !Ffg.justified(w.ffg.previousWeight, w.totals)
        ) revert BadTransition();
        w.history = TrialHistory.open(311, link.parent.state.txHistoryAcc, link.peaks);
        w.branch = Branch(parent.blockRoot, link.middle, base.seed, base.mix);
        w.nextSeed = base.mix;
    }

    function _step(Work memory w, uint64 epoch, bytes32 previous, bytes32 current) private pure {
        if (!Ffg.justified(w.ffg.currentWeight, w.totals)) revert BadTransition();
        w.ffg = Ffg.step(w.ffg, epoch, previous, current, w.totals, w.totals);
        Ffg.retain(w.ffg, Ffg.retentionFloor(epoch + 1, 2, 0));
        if (
            w.ffg.finalized.epoch != epoch - 1 || w.ffg.finalized.root != previous || w.ffg.current.epoch != epoch
                || w.ffg.current.root != current
        ) revert BadTransition();
    }

    /// Returns the hypothetical application inputs and comparison values.
    /// The guest must separately check every signature against this exact PI.
    function project(Evidence calldata link) external view returns (Projection memory out) {
        if (keccak256(msg.data[4:]) != keccak256(abi.encode(link))) revert BadFrame();
        FinalizedState memory selected = _point(link.selected, 296);
        Work memory w = _base(link, selected);
        out.selected = selected.blockRoot;
        out.support = w.ffg.currentWeight;
        _step(w, 38, out.selected, link.middle);
        Record[9] memory rows;
        for (uint64 i; i < 9; ++i) {
            uint64 slot = 312 + i;
            Frame calldata f = link.frames[i];
            _fields(f.state, slot);
            if (slot == 320) {
                out.endorsing = w.ffg.currentWeight;
                _step(w, 39, link.middle, w.target);
            }
            bytes32 parent = w.branch.parent;
            bytes memory context;
            uint32 voter;
            (rows[i], context, voter) = _frame(w, slot, f.header, StateV2.hash(f.state));
            if (voter != 0) {
                uint32 ix = voter - 1;
                uint32 bit = uint32(1) << ix;
                if (
                    w.seen & bit != 0
                        || !Ffg.count(w.ffg, slot / 8, 39, Ffg.Point(38, link.middle), prefix.activeWeight(DAY, ix))
                ) {
                    revert BadVote();
                }
                w.seen |= bit;
            }
            if (TrialHistory.append(w.history, parent, context) != f.state.txHistoryAcc) revert BadHistory();
            openings.realized(w.branch.parent, f.finality, w.ffg);
        }
        if (w.seen != 63) revert BadVote();
        out.publicInput = _digest(rows);
        out.target = w.target;
        out.terminal = w.branch.parent;
        out.afterCarry = w.ffg.previousWeight;
        out.lastFinalized = w.ffg.finalized.root;
    }
}
