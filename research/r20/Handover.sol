// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Observation, PinnedReader} from "./FinalizedArchive.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";

interface IRuleCalendar {
    function effectiveRule(uint64 atSlot) external view returns (uint32 version, bytes32 schedulePrefix);
}

/// Isolated positive-path trial for the agreed 211-byte record. The
/// authenticated source verifier must have checked every transition to E.
/// The table cannot install a new electorate in that verifier. Its consumer
/// must bind keys and weights to the actual ordered lists before counting.
abstract contract BaseHandover is PinnedReader {
    function schema() public pure virtual returns (bytes4);
    error BadClock();
    error BadAuthority();
    error WrongPlan();
    error WrongRoster();
    error UnavailableTable();
    error AlreadyOpened();

    struct Plan {
        bytes32 identitiesHash;
        bytes32 weightsHash;
        uint32 count;
        uint64 w;
        uint64 x;
        uint64 f;
    }

    uint64 private constant DAY_MS = 86400000;
    uint64 public immutable genesisMs;
    uint32 public immutable slotMs;
    uint32 public immutable fixMs;
    mapping(uint32 day => Plan) private plans;

    event Opened(
        uint32 indexed day,
        bytes32 indexed origin,
        bytes32 indexed roster,
        uint64 activationSlot,
        bytes32 identitiesHash,
        bytes32 weightsHash
    );

    /// Pin the old clock and UTC fix time. The old plan uses the active
    /// prefix at the start of the fix epoch. The native replay verifies
    /// the successor schedule separately when it crosses the boundary.
    constructor(Origin memory origin, uint64 genesis, uint32 slot, uint32 fix) PinnedReader(origin) {
        if (genesis == 0 || slot == 0 || slot > DAY_MS || fix >= DAY_MS) revert BadClock();
        genesisMs = genesis;
        slotMs = slot;
        fixMs = fix;
    }

    function firstSlot(uint32 day) public view returns (uint64) {
        uint256 start = uint256(day) * DAY_MS;
        if (start <= genesisMs) revert BadClock();
        return uint64((start - genesisMs + slotMs - 1) / slotMs);
    }

    function _context(Observation calldata o, uint32 day, uint64 activationSlot) private view {
        FinalizedState calldata e = o.selected;
        if (
            e.nativeTimeMs / DAY_MS + 1 != day || uint256(genesisMs) + uint256(slotMs) * e.slot != e.nativeTimeMs
                || e.slot >= activationSlot || e.nativeTimeMs % DAY_MS < fixMs
        ) revert BadClock();
        // The first slot of the new day is already too late. A vote
        // arriving in that block cannot repair either of these tests.
        if (
            o.votingRoster != e.rosterRoot || o.realizedAt <= e.slot || o.supportedThrough < o.realizedAt
                || o.supportedThrough >= activationSlot
        ) revert BadAuthority();
    }

    function _fixPrefix(uint32 day) private view returns (bytes32 prefix) {
        uint256 instant = uint256(day - 1) * DAY_MS + fixMs;
        if (instant < genesisMs) revert BadClock();
        uint64 fixSlot = uint64((instant - genesisMs + slotMs - 1) / slotMs);
        uint32 version;
        (version, prefix) = IRuleCalendar(address(archive)).effectiveRule(fixSlot - fixSlot % 8);
        if (version != _sourceRule() || prefix == 0) revert WrongPlan();
    }

    function _plan(bytes calldata v, bytes32 prior, uint32 day, uint64 start, bytes32 next)
        private
        view
        returns (Plan memory p, uint8 flags)
    {
        if (
            v.length != 211 || bytes4(v[:4]) != schema() || bytes32(v[4:36]) != prior
                || uint64(bytes8(v[36:44])) != start || uint32(bytes4(v[44:48])) != day || bytes32(v[48:80]) != next
                || next == 0 || bytes32(v[80:112]) != _fixPrefix(day) || uint32(bytes4(v[112:116])) != _sourceRule()
                || uint16(bytes2(v[116:118])) != 1
        ) revert WrongPlan();
        p.count = uint32(bytes4(v[118:122]));
        p.w = uint64(bytes8(v[122:130]));
        p.x = uint64(bytes8(v[130:138]));
        p.f = uint64(bytes8(v[138:146]));
        flags = uint8(v[146]);
        p.identitiesHash = bytes32(v[147:179]);
        p.weightsHash = bytes32(v[179:211]);
        // A regular list can carry the native CAP_INACTIVE bit.
        // A held list or deferral needs separately checked native semantics.
        if (
            p.count == 0 || p.count > 4096 || p.w == 0 || uint256(p.x) + p.f > p.w || flags > 1 || p.identitiesHash == 0
                || p.weightsHash == 0
        ) revert WrongPlan();
    }

    function _roster(bytes calldata r, uint32 day, bytes32 next, Plan memory p, uint8 flags) private pure {
        if (
            r.length != 101 || bytes4(r[:4]) != 0x0c170001 || bytes32(r[4:36]) != next
                || uint32(bytes4(r[68:72])) != p.count || uint32(bytes4(r[72:76])) == 0
                || uint32(bytes4(r[72:76])) > p.count || uint64(bytes8(r[76:84])) != p.w
                || uint64(bytes8(r[84:92])) != p.x || uint64(bytes8(r[92:100])) != p.f || uint8(r[100]) != flags
        ) revert WrongRoster();
        bytes32 top = bytes32(r[36:68]);
        if (
            top == 0
                || keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"), day, p.count, top, p.w, p.x, p.f)) != next
        ) revert WrongRoster();
    }

    function _bindRoots(uint32, bytes32, bytes32) internal virtual {}

    /// Both records must open at a previously accepted old-day block.
    /// This function never consults a relay-supplied time or a new-day vote.
    function open(Observation calldata o, uint32 day, bytes calldata planProof, bytes calldata rosterProof) external {
        if (plans[day].count != 0) revert AlreadyOpened();
        uint64 start = firstSlot(day);
        _context(o, day, start);
        bytes calldata v = _open(o, abi.encodePacked(hex"0c29", day), planProof);
        bytes calldata r = _open(o, abi.encodePacked(hex"0c17", day), rosterProof);
        // nextRosterHeight is a slot in the StateV2 preimage.
        bytes32 next = bytes32(planProof[322:354]);
        if (uint64(bytes8(planProof[354:362])) != start) revert WrongPlan();
        (Plan memory p, uint8 flags) = _plan(v, o.selected.rosterRoot, day, start, next);
        _roster(r, day, next, p, flags);
        _bindRoots(day, o.selected.rosterRoot, next);
        plans[day] = p;
        emit Opened(day, o.selected.blockRoot, next, start, p.identitiesHash, p.weightsHash);
    }

    function _table(uint32 day)
        internal
        view
        returns (bytes32 identitiesHash, bytes32 weightsHash, uint32 count, uint64 w, uint64 x, uint64 f)
    {
        Plan storage p = plans[day];
        if (p.count == 0) revert UnavailableTable();
        return (p.identitiesHash, p.weightsHash, p.count, p.w, p.x, p.f);
    }
}

/// Earlier laboratory schema. Only checks the key column. Do not use
/// this value to infer continuity of any account or backup assignment.
contract Handover is BaseHandover {
    constructor(Origin memory origin, uint64 genesis, uint32 slot, uint32 fix)
        BaseHandover(origin, genesis, slot, fix)
    {}

    function schema() public pure override returns (bytes4) {
        return 0x0c290001;
    }

    function table(uint32 day)
        external
        view
        returns (bytes32 keysHash, bytes32 weightsHash, uint32 count, uint64 w, uint64 x, uint64 f)
    {
        return _table(day);
    }
}
