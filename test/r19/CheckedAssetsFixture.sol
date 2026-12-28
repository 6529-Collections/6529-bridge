// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PostGapReplay} from "./CheckedScheduleFixture.sol";
import {AttestedReplay, AttestedFixture} from "./PaidNetworkFixture.sol";

contract CheckedAssetsReplay is AttestedReplay {
    constructor() PostGapReplay(0xd44a9424449e5e951054c7f1ae16214e7509f29161f06cfc29e80e2d57e4c42b, 490) {}

    // The validator activates a second Rule Set 19 row at slot 456.
    function scheduleAt(uint64 slot) public view override returns (bytes32) {
        if (slot < 456) return 0xa7d92d65d7247f8c1629d5ae09db524ae640d918011b58a4a7d23518cdc2bfe1;
        return SCHEDULE;
    }

    bytes32 private pendingEvents;
    uint64 private pendingHead;

    // All event lists in this history arrive intact in the next block.
    // Rebuild chain-tx eth_lines::links from the CE event fields. The
    // fixture pins lines 1, 3 and 4 to addresses of that repeated byte.
    function checkEvents(bytes calldata item) private {
        if (
            item.length < 50 || bytes2(item[:2]) != 0x0005 || uint64(bytes8(item[2:])) != pendingHead
                || uint32(bytes4(item[10:])) != 0
        ) revert WrongHeader();
        uint256 n = uint32(bytes4(item[14:]));
        if (n == 0 || n > 5) revert WrongHeader();
        bytes32[] memory leaves = new bytes32[](n);
        uint256 pos = 18;
        for (uint256 i; i < n; ++i) {
            bytes calldata e = item[pos:];
            uint16 line = uint16(bytes2(e[:2]));
            if (line != 1 && line != 3 && line != 4) revert WrongHeader();
            uint32 topics = uint32(bytes4(e[14:]));
            if (topics == 0 || topics > 4) revert WrongHeader();
            uint256 data = 18 + 32 * uint256(topics);
            uint32 size = uint32(bytes4(e[data:]));
            if (size > 160 || size != uint32(bytes4(e[data + 4:]))) revert WrongHeader();
            uint256 end = data + 8 + size;
            leaves[i] = keccak256(
                abi.encode(
                    keccak256("6529.EthEvent.v1"),
                    line,
                    uint160(type(uint160).max / 255 * line),
                    uint64(bytes8(e[2:])),
                    uint32(bytes4(e[10:])),
                    keccak256(e[14:data]),
                    size,
                    keccak256(e[data + 8:end])
                )
            );
            pos += end;
        }
        bytes32 link = keccak256(abi.encode(keccak256("6529.EthEvents.v1"), 0, bytes32(0)));
        if (pos + 32 != item.length || bytes32(item[pos:]) != link) revert WrongHeader();
        while (n > 0) link = keccak256(abi.encode(keccak256("6529.EthEventLink.v1"), leaves[--n], link));
        if (link != pendingEvents) revert WrongHeader();
        delete pendingEvents;
        delete pendingHead;
    }

    function auxiliarySection(uint64 slot, bytes[] calldata items) internal override returns (uint16) {
        if (slot == 436 || slot == 450 || slot == 465 || slot == 467 || slot == 481) {
            checkHead(slot, items, slot < 465);
            if (slot >= 465) {
                pendingEvents = bytes32(items[0][114:]);
                pendingHead = uint64(bytes8(items[0][2:]));
            }
        } else if (slot == 466 || slot == 468 || slot == 482) {
            if (items.length != 1) revert WrongHeader();
            checkEvents(items[0]);
        } else {
            revert WrongHeader();
        }
        return 2;
    }
}

abstract contract CheckedAssetsFixture is AttestedFixture {
    function loadAssetsHistory() internal {
        cpVm.prank(0x6666666666666666666666666666666666666666);
        replay = new CheckedAssetsReplay();
        require(address(replay) == 0x7aD433D0ff96aBd765A68dB880Ee45143f790a79);
        loadSignedFrames(cpVm.readFile("fixtures/r19/checked-assets/history.json"));
    }
}
