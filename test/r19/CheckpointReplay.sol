// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "../../src/r19/ICheckpoints.sol";
import {StateFields, StateV2} from "../../src/StateV2.sol";
import {CheckpointBls} from "./CheckpointBls.sol";

/// Offline Rule Set 19 fixture only. One occupied block per hour, two slots
/// per epoch, one aggregate at most, immediate parent votes with unit counts.
/// Only the primary proposer and the complete slot committee are supported.
/// Block execution and fork choice remain outside this test.
abstract contract CheckpointReplay is ICheckpoints {
    // Subclasses bind the entire starting tuple. The replay has no API to
    // install a pin, switch profile, or change branches on the fly.
    struct Profile {
        bytes32 parent;
        bytes32 schedule;
        bytes32 initialRoster;
        bytes32 initialMix;
        uint64 parentHeight;
        uint64 firstSlot;
        uint64 lastSlot;
        uint64 fixSlot;
    }

    error WrongProfile();
    error WrongRoster();
    error WrongHeader();
    error WrongVote();
    error UnknownCheckpoint();

    struct Entry {
        bytes32 account;
        bool active;
        bool first;
        bytes32 keyId;
        bytes pubkey;
        bytes uncompressed;
        uint64 weight;
    }

    struct Day {
        bytes32 root;
        uint64 w;
        uint64 x;
        uint64 f;
        uint64[] weights;
        bool[] active;
        bytes32[] accounts;
        bytes32 announcedBy;
        bytes32[] ids;
    }

    struct Vote {
        bytes encoded;
        uint32[] keyIndices;
        bytes uncompressed;
    }

    struct Transaction {
        uint16 code;
        uint32 detail;
        uint128 feePaid;
        uint64 ruUsed;
        bytes32 id;
        bytes signatures;
        uint32 size;
    }

    struct Frame {
        Transaction[] txs;
        // Optional section item, followed by its witness when required.
        bytes[] auxiliary;
        bytes context;
        bytes randao;
        bytes header;
        bytes proposal;
        bytes state;
        Vote[] votes;
    }

    struct Point {
        uint64 epoch;
        bytes32 root;
    }

    struct Observation {
        bytes32 commitment;
        bytes32 outbox;
        bytes32 exportHash;
        bytes32 exportAcc;
        uint64 height;
        uint64 nativeTime;
        uint64 finalAt;
        uint32 version;
    }

    uint64 public constant START = 20769 * 86400000;
    uint64 public constant SLOT = 3600000;
    bytes32 public constant NETWORK = bytes32(type(uint256).max / 255 * 7);
    bytes32 public immutable SCHEDULE;
    bytes32 public immutable ANCHOR;
    bytes32 public immutable FIRST_ROSTER;
    uint64 public immutable firstSlot;
    uint64 public immutable lastSlot;
    uint64 private immutable fixSlot;
    uint64 private immutable parentHeight;
    bytes32 public immutable initialMix;
    bytes32 public mix;
    mapping(uint64 => bytes32) private epochMix;
    uint64 public height;
    bytes32 public head;
    uint8 public bits;
    Point public previous;
    Point public current;
    Point public finalized;
    uint64 public previousWeight;
    uint64 public currentWeight;

    mapping(uint32 => Day) internal daysById;
    mapping(bytes32 => bytes) internal keys;
    mapping(uint64 => mapping(bytes32 => bool)) private seen;
    mapping(uint64 => bytes32) private targets;
    mapping(bytes32 => Observation) private observed;
    mapping(bytes32 => bool) private relayed;

    event Replayed(uint64 indexed height, bytes32 indexed root);
    event AcceptedFixture(uint64 indexed epoch, bytes32 indexed root, uint64 finalAt);
    event OpenedRoster(uint32 indexed day, bytes32 indexed root);

    function destinationChain() public pure virtual returns (uint256) {
        return 31337;
    }

    function checkBranch(uint64, bytes32) internal view virtual {}

    constructor(Profile memory profile) {
        if (block.chainid != destinationChain()) revert WrongProfile();
        ANCHOR = profile.parent;
        SCHEDULE = profile.schedule;
        FIRST_ROSTER = profile.initialRoster;
        firstSlot = profile.firstSlot;
        lastSlot = profile.lastSlot;
        fixSlot = profile.fixSlot;
        height = parentHeight = profile.parentHeight;
        head = ANCHOR;
        if (firstSlot == 1) targets[0] = ANCHOR;
        daysById[dayOf(firstSlot)].root = FIRST_ROSTER;
        mix = initialMix = profile.initialMix;
    }

    function dayOf(uint64 slot) internal pure returns (uint32) {
        return uint32(START / 86400000 + slot / 24);
    }

    /// Rebuild the validator's ordered Merkle sum tree, carrying odd leaves unchanged.
    function openRoster(uint32 day, Entry[] calldata entries) external {
        Day storage d = daysById[day];
        uint256 n = entries.length;
        if (block.chainid != destinationChain() || n == 0 || n > 6 || d.root == 0 || d.ids.length != 0) {
            revert WrongRoster();
        }
        bytes32[] memory hashes = new bytes32[](n);
        uint64[] memory sums = new uint64[](n);
        for (uint256 i; i < n; ++i) {
            Entry calldata e = entries[i];
            if (
                (e.first && e.active) || (i > 0 && entries[i - 1].keyId >= e.keyId)
                    || keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(e.pubkey))) != e.keyId
            ) {
                revert WrongRoster();
            }
            hashes[i] = keccak256(
                abi.encode(keccak256("6529.ChainRosterLeaf.v1"), e.keyId, e.account, e.weight, e.first, e.active)
            );
            sums[i] = e.weight;
            if (e.active) d.x += e.weight;
            if (e.first) d.f += e.weight;
            d.weights.push(e.weight);
            d.accounts.push(e.account);
            d.active.push(e.active);
            d.ids.push(e.keyId);
            keys[e.keyId] = CheckpointBls.key(e.pubkey, e.uncompressed);
        }
        while (n > 1) {
            for (uint256 i; i < n; i += 2) {
                if (i + 1 == n) {
                    hashes[i / 2] = hashes[i];
                    sums[i / 2] = sums[i];
                } else {
                    hashes[i / 2] = keccak256(
                        abi.encode(keccak256("6529.MerkleSumNode.v1"), hashes[i], sums[i], hashes[i + 1], sums[i + 1])
                    );
                    sums[i / 2] = sums[i] + sums[i + 1];
                }
            }
            n = (n + 1) / 2;
        }
        d.w = sums[0];
        if (
            keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"), day, entries.length, hashes[0], d.w, d.x, d.f))
                != d.root
        ) {
            revert WrongRoster();
        }
        if (day != dayOf(firstSlot) && observed[d.announcedBy].finalAt == 0) {
            // During the checked trace's stall the new day has been announced
            // but the announcement has not finalized. Permit no authority
            // change: regenerate the prior day's root from the full list and
            // require that day's first checkpoint to be final.
            uint64 priorEpoch = (uint64(day) - 1 - START / 86400000) * 12;
            bytes32 priorRoot = keccak256(
                abi.encode(keccak256("6529.ChainRosterRoot.v1"), day - 1, entries.length, hashes[0], d.w, d.x, d.f)
            );
            if (day != 20789 || observed[targets[priorEpoch]].finalAt == 0 || priorRoot != daysById[day - 1].root) {
                revert WrongRoster();
            }
        }
        emit OpenedRoster(day, d.root);
    }

    function relay(Frame calldata frame) public {
        if (block.chainid != destinationChain() || block.timestamp == 0 || block.timestamp > type(uint64).max) {
            revert WrongProfile();
        }
        bytes32 id = keccak256(abi.encode(frame));
        if (relayed[id]) return;
        uint64 slot = firstSlot + (height - parentHeight);
        if (slot > lastSlot) revert WrongProfile();
        if (frame.votes.length > 1) revert WrongVote();
        bytes32 root = readHeader(slot, frame);
        checkBranch(slot, root);
        if (slot % 2 == 0) {
            targets[slot / 2] = root;
            step(slot / 2 - 1);
        }
        if (frame.votes.length == 1) count(slot, frame.votes[0]);
        relayed[id] = true;
        head = root;
        ++height;
        emit Replayed(height, root);
    }

    function scheduleAt(uint64) public view virtual returns (bytes32) {
        return SCHEDULE;
    }

    function readHeader(uint64 slot, Frame calldata frame) private returns (bytes32 root) {
        // SignedBlockHeader v1 has 318 fixed bytes, a four-byte resource
        // count, 25 bytes per resource, then the 96-byte proposal signature.
        bytes calldata h = frame.header;
        if (h.length < 418 || bytes4(h) != hex"41010001" || frame.state.length != 576) revert WrongHeader();
        uint32 n = uint32(bytes4(h[318:]));
        if (n > 8 || h.length != 418 + 25 * n) revert WrongHeader();
        (bytes32 tag, StateFields memory s) = abi.decode(frame.state, (bytes32, StateFields));
        if (
            tag != keccak256("6529.State.v2") || s.networkId != NETWORK || s.ruleVersion != 19
                || s.ruleScheduleRoot != scheduleAt(slot) || s.height != height + 1 || s.epoch != slot / 2
                || s.nativeTime != START + SLOT * slot
        ) revert WrongProfile();
        bytes32 commitment = StateV2.hash(s);
        if (
            bytes32(h[4:]) != NETWORK || uint32(bytes4(h[36:])) != 19 || uint64(bytes8(h[40:])) != slot
                || uint64(bytes8(h[48:])) != s.height || bytes32(h[56:]) != head || bytes32(h[216:]) != commitment
        ) revert WrongHeader();
        bytes32 proposer = bytes32(h[88:]);
        checkDay(slot, s, proposer);
        checkReveal(slot, frame, proposer);
        checkBody(slot, frame, proposer);
        bytes32 fields = keccak256(
            abi.encode(
                keccak256("6529.BlockHeaderFields.v1"),
                NETWORK,
                19,
                slot,
                s.height,
                head,
                proposer,
                keccak256(h[120:216]),
                bytes32(h[248:]),
                bytes32(h[280:]),
                uint32(bytes4(h[312:])),
                uint16(bytes2(h[316:])),
                keccak256(h[318:h.length - 96])
            )
        );
        root = keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), 1, commitment, fields));
        bytes32 digest = keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), NETWORK, slot, root));
        CheckpointBls.verify(
            digest, bytes.concat(keys[proposer], bytes32(uint256(1))), h[h.length - 96:], frame.proposal
        );
        if (slot % 24 == fixSlot) daysById[dayOf(slot) + 1].announcedBy = root;
        observed[root] = Observation(
            commitment, s.outboxRoot, s.tdhExportHash, s.tdhExportAcc, s.height, s.nativeTime, 0, s.ruleVersion
        );
    }

    function section(uint16 id, bytes calldata item) private pure returns (bytes32) {
        bytes32 leaf = keccak256(abi.encode(keccak256("6529.BodyItem.v1"), id, keccak256(item)));
        bytes32 root = keccak256(abi.encode(keccak256("6529.BodySection.v1"), 1, leaf));
        return keccak256(abi.encode(keccak256("6529.BodySectionLeaf.v1"), id, root));
    }

    // The mapped trace can carry one AUTH. The paid NETWORK trace
    // overrides this hook for an ETH_HEAD_ATTEST in SYSTEM.
    function auxiliarySection(uint64, bytes[] calldata items) internal virtual returns (uint16) {
        if (items.length != 1) revert WrongHeader();
        return 4;
    }

    function checkBody(uint64 slot, Frame calldata frame, bytes32 proposer) private {
        bytes calldata h = frame.header;
        bytes calldata context = frame.context;
        if (
            context.length != 128 || uint64(bytes8(context)) != slot
                || uint64(bytes8(context[8:])) != START + SLOT * slot || uint64(bytes8(context[16:])) != slot / 2
                || uint32(bytes4(context[24:])) != dayOf(slot) || uint32(bytes4(context[28:])) != 19
                || bytes32(context[32:]) != head || bytes32(context[64:]) != proposer
        ) revert WrongHeader();
        bytes32 top = section(1, context);
        uint256 size = 8 + 10 + context.length;
        uint256 numSections = 1 + frame.votes.length;
        uint16 extra;
        if (frame.auxiliary.length > 0) {
            // The asset trace combines SYSTEM and TXS only in blocks without votes.
            if (frame.txs.length != 0 && frame.votes.length != 0) revert WrongHeader();
            extra = auxiliarySection(slot, frame.auxiliary);
            size += 10 + frame.auxiliary[0].length;
            numSections++;
            if (extra == 2) {
                top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), top, section(2, frame.auxiliary[0])));
            }
        }
        if (frame.votes.length == 1) {
            bytes calldata item = frame.votes[0].encoded;
            top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), top, section(3, item)));
            size += 10 + item.length;
        }
        if (extra == 4) {
            top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), top, section(4, frame.auxiliary[0])));
        }
        if (frame.txs.length > 0) {
            (bytes32 txSection, uint256 extraSize) = transactions(frame.txs, bytes32(h[280:]));
            top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), top, txSection));
            size += extraSize;
            numSections++;
        }
        if (
            keccak256(abi.encode(keccak256("6529.BodyRoot.v1"), numSections, top)) != bytes32(h[248:])
                || uint32(bytes4(h[312:])) != size || uint16(bytes2(h[316:])) != 1
        ) revert WrongVote();
    }

    // Check the ordered TXS and result commitments. Execution, the EIP-712
    // body hash and transaction signature checks remain with the validator.
    function transactions(Transaction[] calldata txs, bytes32 expected) private pure returns (bytes32, uint256) {
        uint256 n = txs.length;
        // For three items the last leaf carries up to the first pair unchanged.
        if (n > 3) revert WrongHeader();
        bytes32 top;
        bytes32 results;
        uint256 size = 6;
        for (uint256 i; i < n; ++i) {
            Transaction calldata item = txs[i];
            bytes32 leaf = keccak256(abi.encode(keccak256("6529.TxLeaf.v1"), item.id, keccak256(item.signatures)));
            bytes32 result = keccak256(
                abi.encode(keccak256("6529.TxResult.v1"), item.id, item.code, item.detail, item.feePaid, item.ruUsed)
            );
            top = i == 0 ? leaf : keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), top, leaf));
            results = i == 0 ? result : keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), results, result));
            size += 4 + uint256(item.size);
        }
        if (keccak256(abi.encode(keccak256("6529.TxResults.v1"), n, results)) != expected) revert WrongHeader();
        bytes32 txRoot = keccak256(abi.encode(keccak256("6529.BodySection.v1"), n, top));
        return (keccak256(abi.encode(keccak256("6529.BodySectionLeaf.v1"), 6, txRoot)), size);
    }

    function checkDay(uint64 slot, StateFields memory s, bytes32 proposer) private {
        uint32 day = dayOf(slot);
        Day storage d = daysById[day];
        if (s.rosterRoot != d.root) revert WrongRoster();
        if (d.w == 0 || !isProposer(slot, d, proposer)) revert WrongRoster();
        Day storage tomorrow = daysById[day + 1];
        if (slot % 24 < fixSlot) {
            if (s.nextRosterRoot != 0 || s.nextRosterHeight != 0) revert WrongRoster();
        } else {
            if (slot % 24 == fixSlot) tomorrow.root = s.nextRosterRoot;
            if (
                s.nextRosterRoot == 0 || s.nextRosterRoot != tomorrow.root
                    || s.nextRosterHeight != slot - slot % 24 + 24
            ) revert WrongRoster();
        }
    }

    function checkReveal(uint64 slot, Frame calldata frame, bytes32 proposer) private {
        bytes32 digest = keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), NETWORK, slot / 2));
        bytes calldata reveal = frame.header[120:216];
        CheckpointBls.verify(digest, bytes.concat(keys[proposer], bytes32(uint256(1))), reveal, frame.randao);
        mix = keccak256(abi.encode(keccak256("6529.ChainRandaoMix.v1"), mix, keccak256(reveal)));
        if (frame.context.length != 128 || bytes32(frame.context[96:]) != mix) revert WrongHeader();
        epochMix[slot / 2] = mix;
    }

    // During the first two epochs, e-2 predates this replay. Both histories begin after an empty span or at genesis.
    function seedMix(uint64 epoch) private view returns (bytes32) {
        return epoch < firstSlot / 2 + 2 ? initialMix : epochMix[epoch - 2];
    }

    // One committee per slot at 5 or 6 seats and a cap of 3. The fixture
    // always includes the entire committee in its shuffled order.
    function checkCommittee(uint64 slot, uint256 n, uint32[] calldata indices) private view {
        uint64 epoch = slot / 2;
        bytes32 seed = keccak256(abi.encode(keccak256("6529.ChainCommittees.v1"), NETWORK, epoch, seedMix(epoch)));
        uint256[] memory perm = new uint256[](n);
        for (uint256 i; i < n; ++i) {
            perm[i] = i;
        }
        for (uint256 i = n - 1; i > 0; --i) {
            uint256 m = n - 1 - i;
            bytes32 draw = keccak256(abi.encode(keccak256("6529.ChainShuffle.v1"), seed, m / 4));
            uint256 j = uint64(bytes8(draw << (64 * (m % 4)))) % (i + 1);
            (perm[i], perm[j]) = (perm[j], perm[i]);
        }
        uint256 first = n * (slot % 2) / 2;
        uint256 last = n * ((slot % 2) + 1) / 2;
        if (indices.length != last - first) revert WrongVote();
        for (uint256 i; i < indices.length; ++i) {
            if (indices[i] != perm[first + i]) revert WrongVote();
        }
    }

    // Both schedules set voteInclusionEpochs=2 and proposerWindowEpochs=4.
    function isProposer(uint64 slot, Day storage d, bytes32 proposer) private view returns (bool) {
        uint64 epoch = slot / 2;
        uint256 n = d.ids.length;
        bool rosterSlot = slot % 8 == 1;
        bool[] memory eligible = new bool[](n);
        uint256 weight;
        uint256 index = n;
        for (uint256 i; i < n; ++i) {
            bytes32 id = d.ids[i];
            if (id == proposer) index = i;
            if (!rosterSlot && epoch >= 7) {
                for (uint64 v = epoch - 7; v <= epoch - 4; ++v) {
                    if (seen[v][id]) {
                        eligible[i] = true;
                        weight += d.weights[i];
                        break;
                    }
                }
            }
        }
        bool restricted = weight * 2 > d.w;
        if (index == n || (restricted && !eligible[index])) return false;
        uint256 draw;
        if (rosterSlot) {
            uint64 offset = uint64(bytes8(keccak256(abi.encode(keccak256("6529.ChainRosterSlot.v1"), NETWORK))));
            uint64 point;
            unchecked {
                point = offset + epoch / 4 * 0x9e3779b97f4a7c15;
            }
            draw = uint256(point) * d.w >> 64;
        } else {
            bytes32 entropy = keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), NETWORK, slot, seedMix(epoch)));
            draw = uint256(entropy) % (restricted ? weight : d.w);
        }
        // Normal draws use key order. A roster slot orders by account, then key.
        uint256 before;
        for (uint256 i; i < n; ++i) {
            if (restricted && !eligible[i]) continue;
            bool earlier = i < index;
            if (rosterSlot && d.accounts[i] != d.accounts[index]) earlier = d.accounts[i] < d.accounts[index];
            if (earlier) before += d.weights[i];
        }
        return before <= draw && draw < before + d.weights[index];
    }

    function count(uint64 slot, Vote calldata vote) private {
        bytes calldata v = vote.encoded;
        uint256 n = vote.keyIndices.length;
        if (
            slot == firstSlot || n == 0 || v.length != 254 + 2 * n || uint64(bytes8(v)) != slot - 1
                || bytes32(v[8:]) != head || uint16(bytes2(v[152:])) != 1 || uint32(bytes4(v[154:])) != n
        ) revert WrongVote();
        uint64 epoch = (slot - 1) / 2;
        Day storage d = daysById[dayOf(slot - 1)];
        if (uint64(bytes8(v[80:])) != epoch || bytes32(v[88:]) != targets[epoch] || bytes32(v[120:]) != d.root) {
            revert WrongVote();
        }
        Point memory source = Point(uint64(bytes8(v[40:])), bytes32(v[48:]));
        bytes32 digest = keccak256(
            abi.encode(keccak256("6529.ChainVote.v1"), NETWORK, slot - 1, head, source, epoch, targets[epoch], d.root)
        );
        checkCommittee(slot - 1, d.ids.length, vote.keyIndices);
        bytes memory signers;
        uint64 weight;
        for (uint256 i; i < n; ++i) {
            uint32 index = vote.keyIndices[i];
            if (index >= d.ids.length || uint16(bytes2(v[158 + 2 * i:])) != 1) revert WrongVote();
            signers = bytes.concat(signers, keys[d.ids[index]], bytes32(uint256(1)));
            bytes32 id = d.ids[index];
            if (!seen[epoch][id]) {
                seen[epoch][id] = true;
                if (d.active[index]) weight += d.weights[index];
            }
        }
        CheckpointBls.verify(digest, signers, v[v.length - 96:], vote.uncompressed);
        bool same = epoch == slot / 2;
        Point memory expected = same ? current : previous;
        if (source.epoch == expected.epoch && source.root == expected.root) {
            if (same) currentWeight += weight;
            else previousWeight += weight;
        }
    }

    // Fixed profile: finalityNum/Den = 2/3, floorNum/Den = 1/2.
    function justified(uint64 epoch, uint64 weight) private view returns (bool) {
        Day storage d = daysById[dayOf(epoch * 2)];
        uint256 active = uint256(d.x) * 2;
        uint256 eligible = d.w - d.f;
        return uint256(weight) * 3 > (active > eligible ? active : eligible);
    }

    function step(uint64 e) private {
        if (e >= 2) {
            Point memory p = previous;
            Point memory c = current;
            previous = c;
            bits = (bits << 1) & 15;
            if (justified(e - 1, previousWeight)) {
                bits |= 2;
                current = Point(e - 1, targets[e - 1]);
            }
            if (justified(e, currentWeight)) {
                bits |= 1;
                current = Point(e, targets[e]);
            }
            // Evaluate last matching rule first, using the pre-shift checkpoints.
            if ((bits & 3 == 3 && c.epoch + 1 == e) || (bits & 7 == 7 && c.epoch + 2 == e)) finalized = c;
            else if ((bits & 6 == 6 && p.epoch + 2 == e) || (bits & 14 == 14 && p.epoch + 3 == e)) finalized = p;
            if (finalized.root != 0 && observed[finalized.root].finalAt == 0) {
                observed[finalized.root].finalAt = uint64(block.timestamp);
                emit AcceptedFixture(finalized.epoch, finalized.root, uint64(block.timestamp));
            }
        }
        previousWeight = currentWeight;
        currentWeight = 0;
    }

    function details(bytes32 root) public view returns (Observation memory o) {
        o = observed[root];
        if (block.chainid != destinationChain() || o.finalAt == 0) revert UnknownCheckpoint();
    }

    function checkpoint(bytes32 root) external view returns (bytes32, bytes32, uint64, uint64, uint64) {
        Observation memory o = details(root);
        return (NETWORK, o.outbox, o.height, o.nativeTime / 1000, o.finalAt);
    }

    function latest(bytes32 network) external view returns (bytes32) {
        if (block.chainid != destinationChain() || network != NETWORK || finalized.root == 0) {
            revert UnknownCheckpoint();
        }
        return finalized.root;
    }
}

/// The original mapped-clock history starts at genesis and has no gaps.
contract MappedReplay is CheckpointReplay {
    constructor()
        CheckpointReplay(Profile({
                parent: 0x2cb0d7af2a3d289c3cdca6bff3e09e51c4abbe85d595b521639049bd900249de,
                schedule: 0x5521d317f75f0edbba4b4a79a5f0ad39152a72774bc3ec45d1070c0f55b0a00d,
                initialRoster: 0xd5a24152383f1b018cd56e052c7a3c0ad9340c370004782769214bd3b7ececd0,
                initialMix: keccak256(
                    abi.encode(keccak256("6529.ChainRandaoAnchor.v1"), NETWORK, keccak256("P61 consensus genesis"))
                ),
                parentHeight: 0,
                firstSlot: 1,
                lastSlot: 34,
                fixSlot: 10
            }))
    {}
}
