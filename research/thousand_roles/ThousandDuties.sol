// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {BlsWindow} from "../../test/r19/shs/BlsWindow.sol";
import {NativeDuty as Duty} from "../../test/r19/shs/NativeDuty.sol";
import {NativeShs} from "../../test/r19/shs/NativeShs.sol";
import {StateProof} from "../../src/r19/StateProof.sol";

interface SeatIds {
    function idsRange(uint32 day, uint32 start, uint32 count) external view returns (bytes32[] memory);
}

/// Read-only fixture data. A leading STOP makes a call inert.
contract RolePage {
    constructor(bytes memory data) {
        bytes memory code = bytes.concat(hex"00", data);
        assembly ("memory-safe") {
            return(add(code, 32), mload(code))
        }
    }
}

/// One registered day of the 1,000-seat synthetic trial. No submitter role.
/// The caller independently binds the BlsWindow deployment, verifies first
/// inclusion across batches and derives each epoch seed from checked history.
contract ThousandDuties {
    error BadSetup();
    error BadReveal();
    error InvalidDuty();
    error WrongRecord();
    error WrongPage();
    error WrongRoleKey();

    event Registered(bytes32 indexed root, bytes32 grant, bytes32 openings);
    event Opened(uint32 indexed page, bytes32 commitment);
    event Ready(bytes32 indexed manifest);

    uint32 private constant DAY = 20747;
    uint32 private constant COUNT = 1000;
    uint32 private constant PAGE = 100;
    uint32 private constant PAGES = COUNT / PAGE;
    uint64 private constant FIRST = 288;
    uint64 private constant LIMIT = 352;
    uint64 private constant FIX_TIME = 20746 * 86400000 + 264 * 300000;
    // key ID (32), vote/proposal/RANDAO keys (40 each), opening head (32)
    uint256 private constant WIDTH = 184;
    bytes32 private constant EMPTY =
        keccak256(hex"00000000000000000000000000000000000000000000000000000000000000000000000000000000");
    BlsWindow public immutable prefix;
    bytes32 public immutable configPin;
    bytes32 public immutable roster;
    bytes32 public immutable network;
    bytes32 public immutable authority;
    NativeShs public immutable verifier;

    bytes32 public manifest;
    uint32 public opened;
    bytes32 private assignment;
    bytes32 private promises;
    bytes32[PAGES] private pages;
    address[PAGES] private tables;
    mapping(bytes32 => bool) private used;

    constructor(BlsWindow window, bytes memory init) {
        if (block.chainid != 31337 || window.grantPin() != 0 || window.slot() != FIRST - 1) revert BadSetup();
        Duty.Config memory c = window.config();
        configPin = Duty.configPin(c);
        if (
            c.cutoverSlot != FIRST || configPin != window.configPin()
                || window.plan()
                    != keccak256(abi.encode(keccak256("6529.RegisteredShsWindow.v1"), window.bootstrap(), configPin))
        ) revert BadSetup();
        (bytes32 root, uint64 epoch, uint64 atSlot, uint64 height, uint32 rule, uint64 time) = window.latest();
        if (root == 0 || epoch != 33 || atSlot != 264 || height != 264 || rule != 1 || time != FIX_TIME) {
            revert BadSetup();
        }
        roster = window.authorized(DAY);
        (bytes32 openedRoot, uint256 n,,,) = window.roster(DAY);
        if (roster == 0 || roster != openedRoot || n != COUNT || window.head() == 0) revert BadSetup();
        verifier = new NativeShs(init);
        prefix = window;
        network = c.networkId;
        authority = root;
    }

    /// Recompute both full native arrays before retaining any page commitment.
    /// Only the old finalized fix may select the assignment and opening heads.
    function register(bytes32[] calldata rows, bytes32[] calldata heads, bytes calldata proof) external {
        if (
            block.chainid != 31337 || assignment != 0 || rows.length != COUNT || heads.length != COUNT
                || msg.data.length > 125000
        ) revert BadSetup();
        bytes calldata value = StateProof.verify(authority, abi.encodePacked(uint16(0x0c28), DAY), proof);
        bytes calldata f = proof[38:458];
        if (
            bytes32(f[:32]) != network || uint32(bytes4(f[32:36])) != 1 || uint64(bytes8(f[36:44])) != 264
                || uint64(bytes8(f[44:52])) != FIX_TIME || uint64(bytes8(f[52:60])) != 33
                || bytes32(f[284:316]) != roster || uint64(bytes8(f[316:324])) != FIRST
                || bytes32(f[388:420]) != prefix.schedule(0)
        ) revert WrongRecord();
        bytes32 grant = keccak256(abi.encode(keccak256("6529.NativeShsDay.v1"), configPin, DAY, roster, rows));
        bytes32 openings =
            keccak256(abi.encode(keccak256("6529.TrialOpenings.v1"), grant, FIRST / 8, (LIMIT - FIRST) / 8, heads));
        if (
            grant == 0 || value.length != 152
                || keccak256(value)
                    != keccak256(
                        abi.encodePacked(hex"0c280001", configPin, roster, grant, openings, COUNT, FIRST, LIMIT)
                    )
        ) revert WrongRecord();
        for (uint32 page; page < PAGES; ++page) {
            bytes32 part;
            for (uint256 i = page * PAGE; i < (page + 1) * PAGE; ++i) {
                if (heads[i] == 0) revert WrongRecord();
                part = keccak256(abi.encode(part, rows[i], heads[i]));
            }
            pages[page] = part;
        }
        assignment = grant;
        promises = openings;
        emit Registered(authority, grant, openings);
    }

    function _key(bytes calldata key) private returns (bytes32 h) {
        h = keccak256(key);
        if (h == EMPTY || used[h]) revert WrongRoleKey();
        used[h] = true;
    }

    /// Orders, key ranges and heads are part of the authenticated page.
    /// All changes, including global uniqueness reservations, roll back on failure.
    function openPage(uint32 page, bytes calldata packed) external {
        if (
            block.chainid != 31337 || assignment == 0 || page >= PAGES || tables[page] != address(0)
                || packed.length != PAGE * WIDTH || msg.data.length > 125000
        ) revert WrongPage();
        bytes32[] memory ids = SeatIds(address(prefix)).idsRange(DAY, page * PAGE, PAGE);
        if (ids.length != PAGE) revert WrongPage();
        bytes32 part;
        for (uint256 i; i < PAGE; ++i) {
            bytes calldata r = packed[i * WIDTH:(i + 1) * WIDTH];
            bytes32 id = bytes32(r[:32]);
            if (id != ids[i] || (i != 0 && id <= ids[i - 1])) revert WrongPage();
            bytes32 row = keccak256(
                abi.encode(
                    keccak256("6529.NativeShsGrant.v1"),
                    id,
                    FIRST,
                    LIMIT - FIRST,
                    _key(r[32:72]),
                    _key(r[72:112]),
                    _key(r[112:152])
                )
            );
            part = keccak256(abi.encode(part, row, bytes32(r[152:])));
        }
        if (part != pages[page]) revert WrongPage();
        tables[page] = address(new RolePage(packed));
        ++opened;
        emit Opened(page, part);
        if (opened == PAGES) {
            manifest = keccak256(
                abi.encode(
                    keccak256("6529.TrialManifest.v1"), configPin, assignment, promises, prefix.head(), uint16(1)
                )
            );
            if (manifest == 0) revert BadSetup();
            emit Ready(manifest);
        }
    }

    /// The selected 40-byte key is immutable once the page opens. The signature
    /// carries a separate physical leaf, which NativeShs checks before verifying.
    function _check(uint8 role, uint64 duty, uint64 included, uint32 index, bytes32 digest, bytes calldata sig)
        private
        view
        returns (bytes32 id, bytes32 head)
    {
        if (
            block.chainid != 31337 || manifest == 0 || index >= COUNT || duty < FIRST || duty >= LIMIT
                || included >= LIMIT || (role == 1 ? included != duty + 1 : included != duty)
        ) revert InvalidDuty();
        address data = tables[index / PAGE];
        uint256 start = 1 + WIDTH * (index % PAGE);
        bytes memory key = new bytes(40);
        uint256 offset = start + 32 + 40 * uint256(role - 1);
        assembly ("memory-safe") {
            extcodecopy(data, 0, start, 32)
            id := mload(0)
            extcodecopy(data, 0, add(start, 152), 32)
            head := mload(0)
            extcodecopy(data, add(key, 32), offset, 40)
        }
        // The assigned physical range is [288,352).
        // forge-lint: disable-next-line(unsafe-typecast)
        uint32 leaf = uint32(duty - FIRST);
        bytes memory message = Duty.message(configPin, assignment, role, duty, id, leaf, digest);
        if (!verifier.verify(key, message, leaf, sig)) revert InvalidDuty();
    }

    function checkProposal(uint64 atSlot, bytes32 seed, uint32 index, bytes32 blockRoot, bytes calldata sig)
        external
        view
    {
        if (blockRoot == 0) revert InvalidDuty();
        bytes32 proposer = prefix.proposerAt(atSlot, seed, index);
        bytes32 digest = keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), network, atSlot, blockRoot));
        (bytes32 id,) = _check(2, atSlot, atSlot, index, digest, sig);
        if (id != proposer) revert InvalidDuty();
    }

    function revealed(uint64 atSlot, uint32 index, bytes32 opening, bytes32 previous, bytes calldata sig)
        external
        view
        returns (bytes32)
    {
        if (opening == 0) revert BadReveal();
        uint64 epoch = atSlot / 8;
        bytes32 digest = keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), network, epoch));
        (, bytes32 head) = _check(3, atSlot, atSlot, index, digest, sig);
        bytes32 h = opening;
        for (uint64 e = FIRST / 8; e <= epoch; ++e) {
            h = keccak256(abi.encodePacked(h));
        }
        if (h != head) revert BadReveal();
        return
            keccak256(abi.encode(keccak256("6529.ChainRandaoMix.v1"), previous, keccak256(abi.encodePacked(opening))));
    }

    function _votes(
        uint64 duty,
        uint64 included,
        bytes32 seed,
        bytes32 parent,
        uint64 sourceEpoch,
        bytes32 source,
        bytes32 target
    ) private view returns (bytes32 digest, uint256[4] memory eligible) {
        if (
            duty < FIRST || duty >= LIMIT || included != duty + 1 || sourceEpoch >= duty / 8 || parent == 0
                || target == 0
        ) {
            revert InvalidDuty();
        }
        uint32[] memory committee = prefix.committeeAt(duty, seed);
        if (committee.length != 125) revert InvalidDuty();
        for (uint256 i; i < committee.length; ++i) {
            uint256 bit = uint256(1) << (committee[i] % 256);
            if (committee[i] >= COUNT || eligible[committee[i] / 256] & bit != 0) revert InvalidDuty();
            eligible[committee[i] / 256] |= bit;
        }
        digest = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"), network, duty, parent, sourceEpoch, source, duty / 8, target, roster
            )
        );
    }

    function _vote(
        uint64 duty,
        uint64 included,
        uint32 index,
        uint256[4] memory eligible,
        bytes32 digest,
        bytes calldata sig
    ) private view returns (uint64 weight) {
        if (index >= COUNT || eligible[index / 256] & (uint256(1) << (index % 256)) == 0) {
            revert InvalidDuty();
        }
        _check(1, duty, included, index, digest, sig);
        weight = prefix.activeWeight(DAY, index);
        if (weight == 0) revert InvalidDuty();
    }

    function checkVote(
        uint64 duty,
        uint64 included,
        uint32 index,
        bytes32 seed,
        bytes32 parent,
        uint64 sourceEpoch,
        bytes32 source,
        bytes32 target,
        bytes calldata sig
    ) external view returns (bytes32 digest, uint64 weight) {
        uint256[4] memory eligible;
        (digest, eligible) = _votes(duty, included, seed, parent, sourceEpoch, source, target);
        weight = _vote(duty, included, index, eligible, digest, sig);
    }

    /// The caller authenticates the exact list and absence pattern from the body.
    function checkVotes(
        uint64 duty,
        uint64 included,
        uint32[] calldata indices,
        bytes32 seed,
        bytes32 parent,
        uint64 sourceEpoch,
        bytes32 source,
        bytes32 target,
        bytes[] calldata sigs
    ) external view returns (bytes32 digest, uint64 totalWeight) {
        if (msg.data.length > 125000 || indices.length == 0 || indices.length > 48 || sigs.length != indices.length) {
            revert InvalidDuty();
        }
        uint256[4] memory eligible;
        (digest, eligible) = _votes(duty, included, seed, parent, sourceEpoch, source, target);
        for (uint256 i; i < indices.length; ++i) {
            if (i != 0 && indices[i] <= indices[i - 1]) revert InvalidDuty();
            totalWeight += _vote(duty, included, indices[i], eligible, digest, sigs[i]);
        }
    }
}
