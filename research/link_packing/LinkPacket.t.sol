// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {LinkPacket, LinkPacketReader} from "./LinkPacket.sol";
import {RegisteredFixture as Fixture} from "../../test/r19/shs/Registered.t.sol";
import {ShsFixture} from "../../test/r19/shs/ShsRelay.t.sol";
import {ShsLink} from "../../test/r19/shs/ShsLink.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {TrialDuties} from "../../test/r19/shs/TrialDuties.sol";
import {StateFacts} from "../../test/r19/state/StateFacts.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";

interface LinkPacketVm {
    function readFileBinary(string calldata name) external view returns (bytes memory);
    function expectRevert(bytes4 selector) external;
}

/// Separate calls measure execution inside a fresh call frame. The caller pays
/// transaction data and base transaction gas separately.
contract PacketBench {
    function packed(ShsLink bridge, StateFacts reader, bytes calldata packet)
        external
        returns (uint256 decodeGas, uint256 totalGas)
    {
        uint256 start = gasleft();
        (bytes memory link, bytes memory nic) = LinkPacket.decode(packet);
        decodeGas = start - gasleft();
        _deliver(bridge, reader, link, nic);
        totalGas = start - gasleft();
    }

    function raw(ShsLink bridge, StateFacts reader, bytes calldata link, bytes calldata nic)
        external
        returns (uint256 totalGas)
    {
        uint256 start = gasleft();
        _deliver(bridge, reader, link, nic);
        return start - gasleft();
    }

    function _deliver(ShsLink bridge, StateFacts reader, bytes memory link, bytes memory nic) private {
        FinalizedState memory record = bridge.advance(link);
        require(record.blockRoot == Fixture.E && record.height == 296 && record.epoch == 37);
        (bool member, bytes memory value) = reader.value(record.blockRoot, ShsFixture.nicKey(), nic);
        require(member && keccak256(value) == keccak256(abi.encodePacked(hex"07040001", int128(36), uint64(1))));
    }
}

contract LinkPacketTest {
    LinkPacketVm private constant VM = LinkPacketVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    event log_named_uint(string key, uint256 val);

    function _input() private view returns (bytes memory link, bytes memory nic) {
        bytes memory body = VM.readFileBinary("fixtures/r19/shs/links-02.abi");
        require(sha256(body) == 0x0978c9d2631d01d9b6c37cff341f33af59b82d08bba7ad8eb4941c579b0647bd);
        (,, bytes[] memory cases) = abi.decode(body, (uint64[], uint64[], bytes[]));
        link = cases[1];
        (,,, nic) = Fixture.load();
    }

    // Gather the transmitted spans in order. Python separately checks all
    // omitted spans and derives the frozen layout from both pinned sources.
    function _packet(bytes memory link, bytes memory nic) private pure returns (bytes memory packet) {
        bytes memory data = bytes.concat(link, nic);
        bytes memory program = LinkPacket.LAYOUT;
        packet = new bytes(LinkPacket.PACKET_BYTES);
        uint256 dst;
        uint256 src;
        for (uint256 i; i < program.length; i += 5) {
            uint256 op;
            assembly ("memory-safe") {
                op := and(mload(add(add(program, 5), i)), 0xffffffffff)
            }
            uint256 n = op >> 28;
            uint256 length = (op >> 17) & 0x7ff;
            require((op & 0x1ffff) + length <= src + n);
            require(dst + n <= packet.length && src + n + length <= data.length);
            assembly ("memory-safe") {
                mcopy(add(add(packet, 32), dst), add(add(data, 32), src), n)
            }
            src += n + length;
            dst += n;
        }
        require(packet.length - dst == data.length - src);
        assembly ("memory-safe") {
            mcopy(add(add(packet, 32), dst), add(add(data, 32), src), sub(mload(data), src))
        }
        require(sha256(packet) == 0xbdff01c0862c731a80ac4754579fd44609b91f5567fd8020cb91550850b4f41b);
    }

    function _setup() private returns (PacketBench bench, ShsLink bridge, StateFacts reader) {
        TrialDuties duties = Fixture.enroll(Fixture.window());
        (Wire.Prior[4] memory prior,,,) = Fixture.load();
        bytes32 pin = keccak256(abi.encode(keccak256("6529.ShsLink.v1"), duties.prefix().plan(), duties.manifest()));
        bridge = new ShsLink(duties, pin, prior[0]);
        reader = new StateFacts(bridge, bridge.bootstrap());
        bench = new PacketBench();
    }

    function testExactDecodedBytes() external {
        (bytes memory a, bytes memory b) = _input();
        LinkPacketReader codec = new LinkPacketReader();
        (bytes memory link, bytes memory nic) = codec.decode(_packet(a, b));
        require(link.length == a.length && keccak256(link) == keccak256(a));
        require(nic.length == b.length && keccak256(nic) == keccak256(b));
        emit log_named_uint("Reader runtime bytes", address(codec).code.length);
    }

    function testRejectDifferentLengths() external {
        LinkPacketReader codec = new LinkPacketReader();
        VM.expectRevert(LinkPacket.WrongPacketLength.selector);
        codec.decode(new bytes(LinkPacket.PACKET_BYTES - 1));
        VM.expectRevert(LinkPacket.WrongPacketLength.selector);
        codec.decode(new bytes(LinkPacket.PACKET_BYTES + 1));
    }

    function testNoImplicitConstants() external {
        LinkPacketReader codec = new LinkPacketReader();
        bytes memory p = new bytes(LinkPacket.PACKET_BYTES);
        (bytes memory a, bytes memory b) = codec.decode(p);
        require(keccak256(a) == keccak256(new bytes(LinkPacket.EVIDENCE_BYTES)));
        require(keccak256(b) == keccak256(new bytes(LinkPacket.NIC_BYTES)));
        // A length-correct packet is transport data only.
        for (uint256 i; i < p.length; ++i) {
            p[i] = 0xff;
        }
        (a, b) = codec.decode(p);
        for (uint256 i; i < a.length; ++i) {
            require(a[i] == 0xff);
        }
        for (uint256 i; i < b.length; ++i) {
            require(b[i] == 0xff);
        }
    }

    function testRegisteredRaw() external {
        (PacketBench bench, ShsLink bridge, StateFacts reader) = _setup();
        (bytes memory link, bytes memory nic) = _input();
        emit log_named_uint("Raw execution gas", bench.raw(bridge, reader, link, nic));
    }

    function testRegisteredPacket() external {
        (PacketBench bench, ShsLink bridge, StateFacts reader) = _setup();
        (bytes memory link, bytes memory nic) = _input();
        (uint256 unpacking, uint256 total) = bench.packed(bridge, reader, _packet(link, nic));
        emit log_named_uint("Decode gas", unpacking);
        emit log_named_uint("Packed execution gas", total);
    }
}
