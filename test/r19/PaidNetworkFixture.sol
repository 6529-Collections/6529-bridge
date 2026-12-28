// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointBls} from "./CheckpointBls.sol";
import {CheckedScheduleFixture, PostGapReplay} from "./CheckedScheduleFixture.sol";

abstract contract AttestedReplay is PostGapReplay {
    // SYSTEM 0x0004. The signed native body carries the synthetic head,
    // event root, source class, all-six bitmap and BLS aggregate.
    // This establishes a native attestation only. Ethereum finality is assumed.
    function checkHead(uint64 slot, bytes[] calldata items, bool emptyEvents) internal view {
        if (items.length != 2) revert WrongHeader();
        bytes calldata item = items[0];
        uint32 day = dayOf(slot);
        if (
            item.length != 252 || bytes2(item[:2]) != 0x0004 || uint32(bytes4(item[146:])) != day || item[150] != 0x01
                || uint32(bytes4(item[151:])) != 1 || item[155] != 0x3f || daysById[day].ids.length != 6
        ) revert WrongHeader();
        bytes32 headLeaf = keccak256(
            abi.encode(
                keccak256("6529.EthHead.v1"),
                uint64(bytes8(item[2:])),
                bytes32(item[10:]),
                bytes32(item[42:]),
                bytes32(item[74:]),
                uint64(bytes8(item[106:]))
            )
        );
        bytes32 events = bytes32(item[114:]);
        if (emptyEvents && events != keccak256(abi.encode(keccak256("6529.EthEvents.v1"), 0, bytes32(0)))) {
            revert WrongHeader();
        }
        bytes32 root = keccak256(abi.encode(keccak256("6529.EthAttestRoot.v1"), headLeaf, events));
        bytes32 digest = keccak256(abi.encode(keccak256("6529.EthAttest.v1"), NETWORK, block.chainid, day, root, 1));
        bytes memory signers;
        for (uint256 i; i < 6; ++i) {
            signers = bytes.concat(signers, keys[daysById[day].ids[i]], bytes32(uint256(1)));
        }
        CheckpointBls.verify(digest, signers, item[156:], items[1]);
    }
}

abstract contract AttestedFixture is CheckedScheduleFixture {
    function readAuxiliary(string memory json, string memory path)
        internal
        pure
        override
        returns (bytes[] memory items)
    {
        bytes[] memory system = abi.decode(cpVm.parseJson(json, string.concat(path, ".system")), (bytes[]));
        if (system.length == 0) return system;
        require(system.length == 1);
        if (bytes2(system[0]) == 0x0005) return system;
        items = new bytes[](2);
        items[0] = system[0];
        items[1] = cpVm.parseJsonBytes(json, string.concat(path, ".systemUncompressed"));
    }
}

/// A separate schedule for the local chain and its open register.
contract PaidNetworkReplay is AttestedReplay {
    constructor() PostGapReplay(0x0cf20d7e3a6be85fa40b08560c71a8f39b8105225753ef6db42d98c95cf52189, 482) {}

    function auxiliarySection(uint64 slot, bytes[] calldata items) internal view override returns (uint16) {
        if (slot != 436) revert WrongHeader();
        checkHead(slot, items, true);
        return 2;
    }
}

abstract contract PaidNetworkFixture is AttestedFixture {
    function loadPaidHistory() internal {
        // CREATE from the fixture sender's nonce zero fixes the address without
        // making the register's bytecode depend on the schedule it appears in.
        cpVm.prank(0x5555555555555555555555555555555555555555);
        replay = new PaidNetworkReplay();
        require(address(replay) == 0x3ADD2A25f91D1a73785A204aC8FB006A0Fc5344B);
        loadSignedFrames(cpVm.readFile("fixtures/r19/checked-network/history.json"));
    }
}
