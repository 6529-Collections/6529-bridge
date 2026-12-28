// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Message, Proof, IBridge} from "./BridgeTypes.sol";
import {StateV2, StateFields} from "./StateV2.sol";
import {Outbox} from "./Outbox.sol";
import {SLH} from "./SLH.sol";

struct Header {
    uint64 height;
    bytes32 parent;
    bytes32 appRoot;
    bytes32 outboxRoot;
    uint32 count;
}

struct Vote {
    uint8 index;
    bytes signature;
}

interface ICheckpointProof {
    function stage(Header calldata h, Vote[] calldata votes) external;
    function submit(Header calldata h, bytes32[] calldata additions, Vote[] calldata votes) external;
}

/// Synthetic single-era light client. All seven public dummy keys comprise the ENTIRE
/// source roster. No committee selection, key replacement, external verifier or trust setter.
/// No live chain or production profile. The toy source finalizes a justified parent
/// on its next justified child. This does not implement live 6529 FFG or prove TDH.
contract CheckpointBridge is ICheckpointProof, IBridge {
    bytes32 public constant GENESIS = keccak256("6529.local.genesis.v1");
    bytes32 public constant RULE = keccak256("6529.local.adjacent.slh-sha2-128s.v1");
    bytes32 constant MESSAGE = keccak256("6529.bridge.message.v1");
    bytes32 constant LINK = keccak256("6529.local.link.v1");
    uint64 public constant START = 1_800_000_000;
    uint64 public constant PERIOD = 240;
    uint64 public constant LAST = 6;
    bytes32 public immutable domain;
    bytes32 public immutable roster;
    uint256 public immutable total;
    bytes32[7] private keys;
    uint64[7] private weights;

    bytes32 public head = GENESIS;
    uint64 public justified;
    uint64 public finalized;
    mapping(uint64 => Header) public headers;
    mapping(address => mapping(uint64 => bool)) public spent;
    // This single-word fixture bitmap covers the complete seven-key roster.
    mapping(bytes32 => uint256) public verified;
    bytes32[] private entries;

    event CheckpointAccepted(
        bytes32 indexed domain, uint64 indexed height, bytes32 indexed checkpoint, bytes32 stateRoot, bytes32 outboxRoot
    );
    event Justified(uint64 indexed height, bytes32 indexed checkpoint, uint256 weight, uint256 voters);
    event Staged(bytes32 indexed checkpoint, uint256 voters);
    event Consumed(address indexed adapter, uint64 indexed nonce, uint64 height, bytes32 leaf);
    event Expired(bytes32 indexed domain, uint64 indexed nonce, bytes32 indexed leaf, address adapter, uint64 deadline);

    constructor() {
        require(block.chainid == 31337, "test network only");
        keys = [
            bytes32(0x01c2072c3134408023d01da7d8c134290515c568d5ade90af899a89989eaa962),
            0xd9dcc7f080fc245efc7c953f5f49ec5c29b4b755e52c9d56c596c1dd4b8a0038,
            0x7628a5c220ba9749aa31ec79f5246e78064154164b0f91e98b9a13fd3dd6abfd,
            0x3ac622f1334d0b2fd80ae396e14a19b382ef4da09b3f93756fa5f63dffcf4a2c,
            0xc1e48272c0d326fe3d60fc2b9009e0f822cb36589b69707788cc5028ad5b8904,
            0xcda7b13e91f73241c2aa066b1561359eb4774cf092c4bf00239968b56ee1b245,
            0x06abd60b5f5f29ce4f54450e843edd80e835e8f9bb7d389d9092819ce41ab99a
        ];
        weights = [uint64(3), 3, 3, 3, 3, 2, 1];
        uint256 sum;
        for (uint256 i; i < keys.length; i++) {
            for (uint256 j; j < i; j++) {
                require(keys[i] != keys[j]);
            }
            sum += weights[i];
        }
        total = sum;
        roster = keccak256(abi.encode(keys, weights));
        domain = keccak256(
            abi.encode(
                keccak256("6529.bridge.domain.v1"),
                GENESIS,
                RULE,
                roster,
                block.chainid,
                address(this),
                uint64(1),
                START,
                PERIOD,
                LAST
            )
        );
    }

    // The source fixture has one height per epoch, a reserved rule version
    // and no roster handover. Other fields stay zero, including ethInputRoot.
    // The native reference ledger commits authenticated input history under appRoot.
    function stateRoot(Header memory h) public view returns (bytes32) {
        StateFields memory fields;
        fields.networkId = GENESIS;
        fields.ruleVersion = type(uint32).max;
        fields.height = h.height;
        fields.epoch = h.height;
        fields.nativeTime = (START + h.height * PERIOD) * 1000;
        fields.appStateRoot = h.appRoot;
        fields.rosterRoot = roster;
        fields.outboxRoot = h.outboxRoot;
        fields.ruleScheduleRoot = RULE;
        return StateV2.hash(fields);
    }

    function digest(Header calldata h) public view returns (bytes32) {
        return keccak256(abi.encode(LINK, domain, h.height, h.parent, stateRoot(h), h.outboxRoot, h.count));
    }

    /// The bounded fixture must not accept new custody when the next checkpoint
    /// can no longer arrive or has no possible finalizing child.
    function depositsOpen() public view returns (bool) {
        return block.chainid == 31337 && justified < LAST - 1 && block.timestamp >= START
            && block.timestamp < START + (LAST - 1) * PERIOD && block.timestamp < START + (justified + 3) * PERIOD;
    }

    function _candidate(Header calldata h) private view returns (bytes32) {
        require(block.chainid == 31337 && h.height == justified + 1 && h.height <= LAST, "height");
        require(h.parent == head && h.appRoot != 0, "ancestry");
        uint256 tick = START + h.height * PERIOD;
        require(block.timestamp >= tick && block.timestamp < tick + 2 * PERIOD, "window");
        return digest(h);
    }

    /// Anyone can pay for some of the verification. Staging cannot update the head,
    /// reserve the next height, select a submitter, or consume a message.
    function stage(Header calldata h, Vote[] calldata votes) external {
        bytes32 id = _candidate(h);
        uint256 bitmap = _verify(id, votes);
        require(bitmap != verified[id], "no progress");
        verified[id] = bitmap;
        emit Staged(id, bitmap);
    }

    function submit(Header calldata h, bytes32[] calldata additions, Vote[] calldata votes) external {
        bytes32 id = _candidate(h);
        uint256 bitmap = _verify(id, votes);
        uint256 weight;
        for (uint256 i; i < keys.length; ++i) {
            if (bitmap & (uint256(1) << i) != 0) weight += weights[i];
        }
        require(weight * 3 > total * 2, "quorum");
        delete verified[id];
        _append(h, additions);
        // A link certifies the new head and finalizes only its immediate parent.
        if (justified > 0) {
            finalized = justified;
            Header storage prev = headers[finalized];
            emit CheckpointAccepted(domain, finalized, head, stateRoot(prev), prev.outboxRoot);
        }
        justified = h.height;
        head = id;
        headers[h.height] = h;
        emit Justified(h.height, id, weight, bitmap);
    }

    function _verify(bytes32 id, Vote[] calldata votes) private view returns (uint256 bitmap) {
        bitmap = verified[id];
        require(votes.length <= keys.length, "too many votes");
        for (uint256 i; i < votes.length; ++i) {
            uint8 k = votes[i].index;
            require(k < keys.length && (i == 0 || k > votes[i - 1].index), "voter order");
            require(SLH.verify(keys[k], id, votes[i].signature), "signature");
            bitmap |= uint256(1) << k;
        }
    }

    // Bounded public replay of the append transition. Never overwrite a prior prefix.
    function _append(Header calldata h, bytes32[] calldata fresh) private {
        require(h.count == entries.length + fresh.length && h.count <= 64, "count");
        require(h.height < LAST || fresh.length == 0, "terminal height");
        for (uint256 i; i < fresh.length; ++i) {
            require(fresh[i] != 0, "empty leaf");
            entries.push(fresh[i]);
        }
        bytes32[] memory all = entries;
        require(Outbox.fold(all) == h.outboxRoot, "outbox");
    }

    function consume(Message calldata m, Proof calldata p) external {
        require(block.chainid == 31337 && msg.sender == m.adapter && m.adapter.code.length > 0, "adapter");
        require(block.number <= m.deadline, "expired");
        bytes32 leaf = _finish(m, p);
        emit Consumed(m.adapter, m.nonce, p.height, leaf);
    }

    /// Permissionless terminal non-delivery. The same spend bit excludes a payout.
    /// The source ledger separately authenticates this log and identifies the original sender.
    function expire(Message calldata m, Proof calldata p) external {
        require(depositsOpen() && m.adapter.code.length > 0, "closed");
        require(block.number > m.deadline, "still live");
        bytes32 leaf = _finish(m, p);
        emit Expired(domain, m.nonce, leaf, m.adapter, m.deadline);
    }

    function _finish(Message calldata m, Proof calldata p) private returns (bytes32 leaf) {
        require(m.nonce > 0 && !spent[m.adapter][m.nonce], "replay");
        require(p.height > 0 && p.height <= finalized, "unfinalized");
        Header storage h = headers[p.height];
        leaf = keccak256(abi.encode(MESSAGE, domain, m));
        require(Outbox.open(leaf, p.index, h.count, p.siblings) == h.outboxRoot, "membership");
        spent[m.adapter][m.nonce] = true;
    }
}
