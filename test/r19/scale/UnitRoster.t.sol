// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {UnitRoster} from "./UnitRoster.sol";

interface UnitVm {
    function expectRevert(bytes4 selector) external;
    function prank(address sender) external;
}

/// Independent Python vectors for ordered keys 1..1601, accounts 20000..21600.
/// Two native committees per slot and a 201-key final duty exercise the
/// difference between native committee boundaries and cached slice offsets.
contract UnitRosterTest {
    UnitVm constant vm = UnitVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 constant ROOT = 0xf7149711ba02cc01bd172ce2b0d9cf78947ce63ad2cf9b9c0921538d20772608;
    bytes32 constant NET = bytes32(uint256(9));
    bytes32 constant MIX = bytes32(uint256(86));

    function _rows(uint256 first, uint256 count) private pure returns (bytes memory data) {
        data = new bytes(73 * count);
        for (uint256 i; i < count; ++i) {
            assembly ("memory-safe") {
                let p := add(add(data, 32), mul(73, i))
                mstore(add(p, 41), 258)
                mstore(add(p, 32), add(20000, add(first, i)))
                mstore(p, add(1, add(first, i)))
            }
        }
    }

    function _proof(uint256 offset) private pure returns (bytes memory) {
        if (offset == 0) {
            return hex"9b5d7e4cb8101e27a9e01e3247bbe07d3cf0f742e9456bc34de9aade29ebb9df3e1145f49a1b37594e345948697fc17e84ffe87c2f6bbcc93733a6ec0b71ddfc";
        }
        if (offset == 512) {
            return hex"ccf67724ec5c04c8b06287de5782f199d3183e89febee12209927b97b484fdba3e1145f49a1b37594e345948697fc17e84ffe87c2f6bbcc93733a6ec0b71ddfc";
        }
        if (offset == 1024) {
            return hex"b83440c9221c55ba5918d09fd40394b50ee124ab4481595806053380b688a3de706d8370e7063b8d88a14799a244fbd1068c9364d9291d6526775a61e2abedf4";
        }
        return hex"5a254a0fd5b27f3c9a688cba4efa467b8a6919ba0999ff660b7c06297401a61c706d8370e7063b8d88a14799a244fbd1068c9364d9291d6526775a61e2abedf4";
    }

    function testMixedSendersAndNativePermutation() external {
        UnitRoster r = new UnitRoster(NET, ROOT, 1601);
        r.append(0, _rows(0, 512), _proof(0));
        vm.expectRevert(UnitRoster.BadOffset.selector);
        r.key(0);
        vm.expectRevert(UnitRoster.BadRoster.selector);
        r.prepare(8, MIX);
        vm.prank(address(55));
        r.append(512, _rows(512, 512), _proof(512));
        r.append(1024, _rows(1024, 512), _proof(1024));
        require(!r.complete());
        r.append(1536, _rows(1536, 65), _proof(1536));
        require(r.complete() && r.next() == 1601 && r.size() == 1601 && r.network() == NET && r.root() == ROOT);
        require(uint256(r.key(0)) == 1 && uint256(r.key(512)) == 513 && uint256(r.key(1600)) == 1601);
        vm.expectRevert(UnitRoster.BadOffset.selector);
        r.key(1601);
        vm.expectRevert(UnitRoster.BadOffset.selector);
        r.append(1536, _rows(1536, 65), _proof(1536));
        vm.expectRevert(UnitRoster.MissingDuty.selector);
        r.slice(64, MIX, 0);
        vm.prank(address(99));
        r.prepare(8, MIX);
        require(r.prepared(8, MIX));
        require(r.indices(64, MIX) == 0x4e84ab0313ec7ccfbbeb123469c5eb1f267a68f7e96a9648a7381a732a016026);
        require(r.slice(64, MIX, 0) == 0x768305f446012868660455d84be0fd08a9285377372e28174ec2a4ad565f358b);
        require(r.indices(71, MIX) == 0x59715867d0cf5dd26256e397a88615e80c0cc180c875159af8495e1797ebef0c);
        require(r.slice(71, MIX, 0) == 0x88b4348c4869730d6cbee8429997d7df66dbefd237833bacfcf31039f1cc2a35);
        require(r.slice(71, MIX, 200) == 0x31e396976d1d09fba39348dc2bacc5eeba6be66a8c29121638d83d4727d6b51b);
        vm.expectRevert(UnitRoster.MissingDuty.selector);
        r.indices(71, NET);
        vm.expectRevert(UnitRoster.MissingDuty.selector);
        r.slice(72, MIX, 0);
        vm.expectRevert(UnitRoster.MissingDuty.selector);
        r.slice(64, MIX, 200);
        vm.expectRevert(UnitRoster.MissingDuty.selector);
        r.slice(71, MIX, 1);
        vm.expectRevert(UnitRoster.BadRoster.selector);
        r.prepare(360, MIX);
    }

    function testWrongOpeningOrOrderDoesNotAdvance() external {
        UnitRoster r = new UnitRoster(NET, ROOT, 1601);
        bytes memory rows = _rows(0, 512);
        vm.expectRevert(UnitRoster.BadOffset.selector);
        r.append(512, rows, _proof(512));
        vm.expectRevert(UnitRoster.BadRoster.selector);
        r.append(0, _rows(0, 511), _proof(0));
        rows[72] = 0x01;
        vm.expectRevert(UnitRoster.BadRoster.selector);
        r.append(0, rows, _proof(0));
        rows[72] = 0x02;
        rows[71] = 0x02;
        vm.expectRevert(UnitRoster.BadRoster.selector);
        r.append(0, rows, _proof(0));
        rows[71] = 0x01;
        vm.expectRevert(UnitRoster.BadProof.selector);
        r.append(0, rows, _proof(512));
        vm.expectRevert(UnitRoster.BadProof.selector);
        r.append(0, rows, bytes.concat(_proof(0), hex"00"));
        require(r.next() == 0);
        r.append(0, rows, _proof(0));
        vm.expectRevert(UnitRoster.BadRoster.selector);
        r.append(512, rows, _proof(512));
        require(r.next() == 512 && !r.complete());
    }

    function testOneKeyAndEmptyDuties() external {
        vm.expectRevert(UnitRoster.BadRoster.selector);
        new UnitRoster(NET, ROOT, 13797);
        UnitRoster r = new UnitRoster(NET, 0xa478fff024fcda52e7152ce4358a0b7dfa038b05da0ea7c0d5e93a1bee7a5ffd, 1);
        r.append(0, _rows(0, 1), "");
        r.prepare(0, MIX);
        vm.expectRevert(UnitRoster.MissingDuty.selector);
        r.indices(0, MIX);
        vm.expectRevert(UnitRoster.MissingDuty.selector);
        r.indices(6, MIX);
        require(r.indices(7, MIX) == keccak256(hex"0000"));
        require(r.slice(7, MIX, 0) == keccak256(abi.encode(uint256(1))));
    }
}
