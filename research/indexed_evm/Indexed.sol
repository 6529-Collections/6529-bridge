// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeDuty} from "../../test/r19/shs/NativeDuty.sol";
import {NativeShs} from "../../test/r19/shs/NativeShs.sol";

/// Temporary raw data carrier for three partial grant inputs in the 4,096-key test.
contract Part {
    constructor(bytes memory blob) {
        bytes memory code = bytes.concat(hex"00", blob);
        assembly ("memory-safe") {
            return(add(code, 32), mload(code))
        }
    }
}

/// Single-use local receipt meter. Assumes the pinned oracle projection,
/// day grant, omitted position, synthetic block roots and inclusion times.
/// No verification of source blocks, real enrollment or finality.
contract Indexed {
    bytes32 constant NET = keccak256("6529.RosterCostTest.network");
    uint64 constant START = 3208;
    uint256 constant ROW = 2352 + 41;
    uint256 constant MAX = 54;

    NativeShs immutable verifier;
    bytes32 immutable roster;
    bytes32 immutable dayGrant;
    bytes32 immutable config;
    bytes32 immutable assignments;
    uint256 immutable missing;

    Part[] private parts;
    bytes32[] private batches;
    uint256 private cursor;
    uint256 private checked;
    uint256 private eligible;
    uint256 private active;
    uint256 private timely;
    uint256 private w;
    uint256 private x;
    uint256 private f;
    uint256 private absent;
    uint256 private absentSlot;

    constructor(bytes memory init, bytes32 root, bytes32 grant, bytes32 oracle, uint256 omission) {
        verifier = new NativeShs(init);
        roster = root;
        dayGrant = grant;
        assignments = oracle;
        missing = omission;
        bytes32 activation = keccak256(abi.encode(keccak256("6529.StockVotes.Activation.v1"), NET, START));
        bytes32 schedule = keccak256(abi.encode(keccak256("6529.StockVotes.Schedule.v1"), NET, START, 8, 30000));
        config = NativeDuty.configPin(NativeDuty.Config(NET, activation, schedule, START, 1, 1));
    }

    function stage(bytes calldata prefix) external {
        require(batches.length == 0 && parts.length < 3 && prefix.length == 600 * 32);
        parts.push(new Part(prefix));
    }

    function _fold(bytes32 previous, bytes32 grantRow, uint256 descriptor) private pure returns (bytes32 output) {
        assembly ("memory-safe") {
            let p := mload(64)
            mstore(p, previous)
            mstore(add(p, 32), grantRow)
            mstore(add(p, 64), descriptor)
            output := keccak256(p, 96)
        }
    }

    // Authenticate all grant hashes at once. The additional projection
    // maps slot-ordered positions to index, weight and status in the oracle.
    function enroll(bytes calldata tail, bytes calldata order) external {
        require(batches.length == 0 && keccak256(order) == assignments);
        uint256 n = order.length / 12;
        require((n == 1000 || n == 2000 || n == 4096) && order.length == 12 * n);
        uint256 offset = parts.length * 600 * 32;
        require(tail.length + offset == n * 32);
        bytes32[] memory rows = new bytes32[](n);
        for (uint256 j; j < parts.length; ++j) {
            Part part = parts[j];
            assembly ("memory-safe") {
                extcodecopy(part, add(add(rows, 32), mul(j, 19200)), 1, 19200)
            }
        }
        assembly ("memory-safe") {
            calldatacopy(add(add(rows, 32), offset), tail.offset, tail.length)
        }
        require(keccak256(abi.encode(keccak256("6529.NativeShsDay.v1"), config, 20747, roster, rows)) == dayGrant);
        uint256[16] memory seen;
        uint256 total;
        uint256 awake;
        uint256 first;
        uint256 previous;
        uint256 used;
        bytes32 acc;
        for (uint256 i; i < n; ++i) {
            uint256 desc = uint96(bytes12(order[12 * i:12 * i + 12]));
            uint256 leaf = desc >> 88;
            uint256 index = (desc >> 72) & 65535;
            uint256 flags = desc & 255;
            uint256 weight = (desc >> 8) & type(uint64).max;
            require(leaf >= previous && leaf < 8 && flags <= 2 && weight > 0 && index < n);
            // One bit for the position within this 256-key bucket.
            // forge-lint: disable-next-line(incorrect-shift)
            uint256 bit = 1 << (index % 256);
            require((seen[index / 256] & bit) == 0);
            seen[index / 256] |= bit;
            total += weight;
            if (flags == 2) awake += weight;
            if (flags == 1) first += weight;
            if (used != 0 && (used == MAX || previous != leaf)) {
                batches.push(acc);
                used = 0;
                acc = 0;
            }
            previous = leaf;
            if (index == missing) {
                require(flags == 2 && leaf < 7);
                absent = weight;
                absentSlot = START + leaf;
            } else {
                acc = _fold(acc, rows[index], desc);
                ++used;
            }
        }
        require(absent != 0 && used != 0);
        batches.push(acc);
        (w, x, f) = (total, awake, first);
    }

    function _head(uint256 slot) internal view returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.StockVotes.Block.v1"), NET, roster, slot));
    }

    function digest(uint256 slot) public view returns (bytes32) {
        return keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"), NET, slot, _head(slot), 400, _head(3200), 401, _head(START), roster
            )
        );
    }

    function _role(bytes32 id, uint256 role) internal view returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.StockVotes.WithheldRole.v1"), NET, roster, id, role));
    }

    function vote(uint64 slot, uint64 included, bytes calldata records)
        external
        returns (uint256 bodyGas, uint256 verifierGas)
    {
        uint256 startGas = gasleft();
        require(slot >= START && slot < START + 8 && included == slot + 1 && included / 8 - slot / 8 < 2);
        require(records.length > 0 && records.length <= MAX * ROW && records.length % ROW == 0);
        // The checked slot interval restricts this to 0 through 7.
        // forge-lint: disable-next-line(unsafe-typecast)
        uint32 leaf = uint32(slot - START);
        bytes32 native = digest(slot);
        uint256 count;
        uint256 delta;
        bytes32 acc;
        for (uint256 i; i < records.length; i += ROW) {
            bytes calldata row = records[i:i + ROW];
            uint256 index = uint32(bytes4(row[:4]));
            require(index < 4096 && uint32(bytes4(row[4:8])) == leaf);
            bytes calldata key = row[8:48];
            bytes32 id = bytes32(row[2352:2384]);
            uint256 info = uint72(bytes9(row[2384:]));
            bytes32 grantRow = keccak256(
                abi.encode(
                    keccak256("6529.NativeShsGrant.v1"), id, START, 8, keccak256(key), _role(id, 2), _role(id, 3)
                )
            );
            acc = _fold(acc, grantRow, (uint256(leaf) << 88) | (index << 72) | info);
            bytes memory expected = NativeDuty.message(config, dayGrant, 1, slot, id, leaf, native);
            require(keccak256(row[48:88]) == keccak256(expected));
            uint256 beforeVerify = gasleft();
            require(verifier.verify(key, expected, leaf, row[88:2352]));
            verifierGas += beforeVerify - gasleft();
            if ((info & 255) == 2) {
                ++count;
                delta += info >> 8;
            }
        }
        require(acc == batches[cursor]);
        ++cursor;
        checked += records.length / ROW;
        eligible += count;
        active += delta;
        if (included < 3216) timely += delta;
        bodyGas = startGas - gasleft();
    }

    function totals() external view returns (uint256[12] memory result) {
        uint256 highest = 2 * x > w - f ? 2 * x : w - f;
        return [w, x, f, absent, absentSlot, checked, eligible, active, timely, highest / 3 + 1, cursor, batches.length];
    }
}
