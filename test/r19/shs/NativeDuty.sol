// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeShs} from "./NativeShs.sol";

/// Local signature layer for the native Validator's synchronized hash
/// signature experiment. The caller authenticates the complete schedule,
/// daily roster and assignment pins. It derives the duty digest and signer
/// from native evidence. This library neither weighs nor finalizes votes.
library NativeDuty {
    error WrongConfig();
    error WrongDay();
    error WrongGrant();
    error WrongSlot();
    error WrongSigner();
    error WrongRole();
    error WrongKeyRange();

    uint8 internal constant VOTE = 1;
    uint8 internal constant PROPOSAL = 2;
    uint8 internal constant RANDAO = 3;
    bytes8 private constant PREFIX = "6529SHS1";
    bytes32 private constant MAIN = 0xf2da16732d8b1807cf341522824d9942be9c3d21def66ac1ee79610191c7dedf;
    bytes32 private constant EMPTY_KEY =
        keccak256(hex"00000000000000000000000000000000000000000000000000000000000000000000000000000000");

    struct Config {
        bytes32 networkId;
        bytes32 activation;
        bytes32 scheduleRoot;
        uint64 cutoverSlot;
        uint16 domainVersion;
        uint16 suiteId;
    }

    /// Only schedules starting at midnight with a fixed number of slots
    /// per day and per epoch. The inclusion rule is from the including block.
    struct Clock {
        uint32 firstDay;
        uint32 slotsPerDay;
        uint16 slotsPerEpoch;
        uint16 voteInclusionEpochs;
    }

    struct Grant {
        bytes32 keyId;
        uint64 firstSlot;
        uint64 slotCount;
        bytes[3] keys;
    }

    struct Day {
        uint32 day;
        bytes32 rosterRoot;
        Grant[] grants;
    }

    struct Enrollment {
        mapping(bytes32 => bytes32) assignments;
        mapping(uint32 => bytes32) pins;
        mapping(uint32 => mapping(uint256 => bytes32)) rows;
    }

    function configPin(Config memory config) internal pure returns (bytes32) {
        if (
            config.networkId == 0 || config.networkId == MAIN || config.activation == 0 || config.scheduleRoot == 0
                || config.cutoverSlot == 0 || config.domainVersion != 1 || config.suiteId != 1
        ) revert WrongConfig();
        return keccak256(
            abi.encode(
                keccak256("6529.NativeShsConfig.v1"),
                config.networkId,
                config.activation,
                config.scheduleRoot,
                config.cutoverSlot,
                config.domainVersion,
                config.suiteId
            )
        );
    }

    function dayOf(Clock memory clock, uint64 slot) internal pure returns (uint32) {
        if (
            clock.slotsPerEpoch == 0 || clock.slotsPerDay == 0 || clock.slotsPerDay % clock.slotsPerEpoch != 0
                || clock.voteInclusionEpochs == 0
        ) revert WrongConfig();
        uint64 offset = slot / clock.slotsPerDay;
        if (offset > type(uint32).max - clock.firstDay) revert WrongDay();
        // The check above bounds the day including its origin.
        // forge-lint: disable-next-line(unsafe-typecast)
        return clock.firstDay + uint32(offset);
    }

    function _start(Clock memory clock, uint64 slot) private pure returns (uint32 day) {
        day = dayOf(clock, slot);
        if (slot % clock.slotsPerDay != 0) revert WrongConfig();
    }

    function _grantHash(Grant memory g) private pure returns (bytes32) {
        if (g.slotCount == 0 || g.slotCount > 1 << 32 || g.firstSlot > type(uint64).max - (g.slotCount - 1)) {
            revert WrongKeyRange();
        }
        bytes32[3] memory hashes;
        for (uint256 i; i < 3; ++i) {
            if (g.keys[i].length != 40) revert WrongGrant();
            hashes[i] = keccak256(g.keys[i]);
            if (hashes[i] == EMPTY_KEY) revert WrongGrant();
        }
        return keccak256(
            abi.encode(
                keccak256("6529.NativeShsGrant.v1"), g.keyId, g.firstSlot, g.slotCount, hashes[0], hashes[1], hashes[2]
            )
        );
    }

    function grantPin(bytes32 config, Day memory day) internal pure returns (bytes32) {
        bytes32[] memory rows = new bytes32[](day.grants.length);
        for (uint256 i; i < rows.length; ++i) {
            rows[i] = _grantHash(day.grants[i]);
        }
        return keccak256(abi.encode(keccak256("6529.NativeShsDay.v1"), config, day.day, day.rosterRoot, rows));
    }

    /// Install only assignments independently authorized for this roster.
    /// New days can preserve a key, never reassign its role, owner or range.
    function bindDay(
        Enrollment storage enrollment,
        Config memory config,
        Clock memory clock,
        Day memory day,
        bytes32 expected,
        bytes32 rosterRoot,
        bytes32[] memory keyIds
    ) internal {
        uint32 first = _start(clock, config.cutoverSlot);
        if (keyIds.length == 0 || day.rosterRoot != rosterRoot || rosterRoot == 0 || day.day < clock.firstDay) {
            revert WrongDay();
        }
        if (
            day.grants.length != (day.day < first ? 0 : keyIds.length) || expected == 0
                || grantPin(configPin(config), day) != expected
                || (enrollment.pins[day.day] != 0 && enrollment.pins[day.day] != expected)
        ) revert WrongGrant();
        for (uint256 i; i < day.grants.length; ++i) {
            Grant memory g = day.grants[i];
            if (g.keyId != keyIds[i] || (i != 0 && g.keyId <= keyIds[i - 1])) revert WrongSigner();
            for (uint8 role = VOTE; role <= RANDAO; ++role) {
                bytes32 publicKey = keccak256(g.keys[role - 1]);
                bytes32 assignment = keccak256(abi.encode(g.keyId, role, g.firstSlot, g.slotCount));
                bytes32 previous = enrollment.assignments[publicKey];
                if (previous == 0) enrollment.assignments[publicKey] = assignment;
                else if (previous != assignment) revert WrongGrant();
            }
        }
        enrollment.pins[day.day] = expected;
    }

    // The transaction's inclusion rule may change. The slot clock is fixed.
    function _row(bytes32 config, Clock memory clock, bytes32 grant, Grant memory g) private pure returns (bytes32) {
        return
            keccak256(abi.encode(config, clock.firstDay, clock.slotsPerDay, clock.slotsPerEpoch, grant, _grantHash(g)));
    }

    /// Optional local index. Verify the same full grant commitment once,
    /// then store one extra word per row for later individual duty checks.
    function bindIndexedDay(
        Enrollment storage enrollment,
        Config memory config,
        Clock memory clock,
        Day memory day,
        bytes32 expected,
        bytes32 rosterRoot,
        bytes32[] memory keyIds
    ) internal {
        bindDay(enrollment, config, clock, day, expected, rosterRoot, keyIds);
        bytes32 pin = configPin(config);
        for (uint256 i; i < day.grants.length; ++i) {
            bytes32 row = _row(pin, clock, expected, day.grants[i]);
            bytes32 existing = enrollment.rows[day.day][i];
            if (existing == 0) enrollment.rows[day.day][i] = row;
            else if (existing != row) revert WrongGrant();
        }
    }

    function message(bytes32 config, bytes32 grant, uint8 role, uint64 slot, bytes32 keyId, uint32 leaf, bytes32 digest)
        internal
        pure
        returns (bytes memory)
    {
        if (role < VOTE || role > RANDAO) revert WrongRole();
        bytes32 root =
            keccak256(abi.encode(keccak256("6529.NativeDuty.v1"), config, grant, role, slot, keyId, leaf, digest));
        return bytes.concat(PREFIX, root);
    }

    function _window(Config memory config, Clock memory clock, uint32 day, uint8 role, uint64 slot, uint64 inclusion)
        private
        pure
    {
        if (role < VOTE || role > RANDAO) revert WrongRole();
        if (slot < config.cutoverSlot || dayOf(clock, slot) != day || day < _start(clock, config.cutoverSlot)) {
            revert WrongSlot();
        }
        if (role == VOTE) {
            dayOf(clock, inclusion);
            if (
                slot >= inclusion
                    || inclusion / clock.slotsPerEpoch - slot / clock.slotsPerEpoch >= clock.voteInclusionEpochs
            ) {
                revert WrongSlot();
            }
        } else if (slot != inclusion) {
            revert WrongSlot();
        }
    }

    /// Pass the grant pin retained by bindDay. Use the duty slot even if
    /// a vote arrived after midnight. Pre-cutover duties cannot use SHS.
    function verifyDuty(
        NativeShs verifier,
        Config memory config,
        Clock memory clock,
        Day memory day,
        bytes32 grant,
        uint8 role,
        uint64 dutySlot,
        uint64 inclusionSlot,
        uint32 index,
        bytes32 keyId,
        bytes32 digest,
        bytes memory signature
    ) internal view returns (bool) {
        bytes32 pin = configPin(config);
        _window(config, clock, day.day, role, dutySlot, inclusionSlot);
        if (grant == 0 || grantPin(pin, day) != grant) revert WrongGrant();
        if (index >= day.grants.length || day.grants[index].keyId != keyId) revert WrongSigner();
        return _verify(verifier, pin, grant, day.grants[index], role, dutySlot, digest, signature);
    }

    function _verify(
        NativeShs verifier,
        bytes32 pin,
        bytes32 grant,
        Grant memory g,
        uint8 role,
        uint64 dutySlot,
        bytes32 digest,
        bytes memory signature
    ) private view returns (bool) {
        if (dutySlot < g.firstSlot || dutySlot - g.firstSlot >= g.slotCount) revert WrongKeyRange();
        // The checked grant bounds every offset at 2^32 - 1.
        // forge-lint: disable-next-line(unsafe-typecast)
        uint32 leaf = uint32(dutySlot - g.firstSlot);
        bytes memory expected = message(pin, grant, role, dutySlot, g.keyId, leaf, digest);
        return verifier.verify(g.keys[role - 1], expected, leaf, signature);
    }

    /// Resolve the native day and index independently of the supplied row.
    /// The row must match the exact enrollment checked by bindIndexedDay.
    function verifyIndexedDuty(
        Enrollment storage enrollment,
        NativeShs verifier,
        Config memory config,
        Clock memory clock,
        Grant memory g,
        uint8 role,
        uint64 dutySlot,
        uint64 inclusionSlot,
        uint32 index,
        bytes32 keyId,
        bytes32 digest,
        bytes memory signature
    ) internal view returns (bool) {
        bytes32 pin = configPin(config);
        uint32 day = dayOf(clock, dutySlot);
        _window(config, clock, day, role, dutySlot, inclusionSlot);
        bytes32 grant = enrollment.pins[day];
        bytes32 row = enrollment.rows[day][index];
        if (g.keyId != keyId || row == 0) revert WrongSigner();
        if (grant == 0 || row != _row(pin, clock, grant, g)) revert WrongGrant();
        return _verify(verifier, pin, grant, g, role, dutySlot, digest, signature);
    }

    /// Same clock as the original 18-rule devnet.
    function verifyIndexedDuty(
        Enrollment storage enrollment,
        NativeShs verifier,
        Config memory config,
        Grant memory g,
        uint8 role,
        uint64 dutySlot,
        uint64 inclusionSlot,
        uint32 index,
        bytes32 keyId,
        bytes32 digest,
        bytes memory signature
    ) internal view returns (bool) {
        return verifyIndexedDuty(
            enrollment,
            verifier,
            config,
            Clock(20746, 288, 8, 2),
            g,
            role,
            dutySlot,
            inclusionSlot,
            index,
            keyId,
            digest,
            signature
        );
    }

    /// The original 18-rule devnet uses five-minute slots and eight per epoch.
    function verifyDuty(
        NativeShs verifier,
        Config memory config,
        Day memory day,
        bytes32 grant,
        uint8 role,
        uint64 dutySlot,
        uint64 inclusionSlot,
        uint32 index,
        bytes32 keyId,
        bytes32 digest,
        bytes memory signature
    ) internal view returns (bool) {
        return verifyDuty(
            verifier,
            config,
            Clock(20746, 288, 8, 2),
            day,
            grant,
            role,
            dutySlot,
            inclusionSlot,
            index,
            keyId,
            digest,
            signature
        );
    }
}
