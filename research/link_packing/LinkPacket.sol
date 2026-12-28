// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// @notice Fixed-layout transport for registered 02b. Check the recovered Link
/// and NIC with the native verifier and the application reader before use.
/// @dev No packet input controls a copy offset, a length or a loop bound.
/// Every signature stays a contiguous literal. No storage or dictionary values.
library LinkPacket {
    error WrongPacketLength();

    uint256 internal constant PACKET_BYTES = 59176;
    uint256 internal constant EVIDENCE_BYTES = 78432;
    uint256 internal constant NIC_BYTES = 740;

    // Each 40-bit command holds a literal length (12 bits), a copy length
    // (11 bits) and the source position (17 bits) in the reconstructed bytes.
    // All copies end at or before their destination. See test_packet.py.
    bytes internal constant LAYOUT = hex"008010000000001e000102103e000000103c0041002036006400403e0040042040009f00004001000200400120020080"
        hex"010000004001c00600be0020001038008000403e02800412000100020040022004003c042200103e02df00203c04e000"
        hex"103e04ff00203e042100003e051f00203c056000103e054000103e03df18906e040900001605de008010079602904006"
        hex"2202004a06620a0104072700801005f100101007ba06004a082206004008e70400b00907001012096000801009710010"
        hex"10097a00004004a004004809e20810ee0aa700203e0ca000003e05bf000040059e00103e0cff0010100b3100003004e7"
        hex"00003e0d3f00103e0d5f0080400480000046026000101402b800001a02da00025202ff0000800440000010029f031010"
        hex"07b20200100972000040098200005a0fa300b012097200303e0d7f0650460f070023ec0da0003010102b01304412480a"
        hex"104e124300240010e000101a12e1006044154802111013570013f013e00010100ff302905015ef0400ce165700040e16"
        hex"b900101218c102005018ea06049c19720010121bc10200501bea02011819320020400c670000400c470000400c270600"
        hex"400d1f00003e0b0000003e04df00103e055f00103e103700103e20bf00103e053f00203c214000103e208000103e057f"
        hex"0020be026000103a02c00020401f9f04120003400200401e6a00004021e002003e103c00003e23e000107e2361001040"
        hex"247f00003e211f8da04e237a8d908c235a0000100d9e0200561ce600101e2238000252225f00008023a00000121e8a02"
        hex"002e0f930000500fd200104e04a000004c390a000014102800001202f700009010330450be21c000103a222000204039"
        hex"9704120022a002024023c08d80502db88d809c36b8020056372600101e3a980002523abf0000803c0000001238ca0201"
        hex"d038f30400c83a1b00103a3a8000204050a10412003b0002017e3c2000003e0cfe0000403cfe001042461f8d80504618"
        hex"8d80505e788d805c4f380200564f8600101e52f8000252531f000080546000001052bf02112c51530020a051eb0400c8"
        hex"527b00103a52e000203e215f042200536002007e548002003e753f00008254fe00003e763e000084555e8d805067788d"
        hex"80507fb88d805c707802005670c600101e7438000252745f00008075a0000012726a02012c72930020a0732b0400c873"
        hex"bb00103a742000203e20df04220074a002017e75c000003e7141000084769e8d805088b88d8050a0f88d805c91b80200"
        hex"56920600101e9578000252959f00008096e000001293aa02012c93d30020a0946b0400c894fb00103a9560002040053f"
        hex"04120095e00202403c208d8050a9f88d809c4f1801f058920500101eb6b8000252b6df000080b820000012b4ea0201d0"
        hex"b5130400c8b63b00103ab6a000203e219f042200b72002017eb8400010c097c08d8050c2388d8050da988d805ccb5802"
        hex"0056cba600101ecf18000252cf3f000080d080000012cd4a02012acd730030a0ce0b0400c8ce9b00103acf0000204002"
        hex"df041200cf8002007ed0a00200363a7f000108b8ba000044d19e8d8050e3988d8050fbd88d805cec98020056ece60010"
        hex"1ef058000252f07f000080f1c0000012ee8a02012ceeb30020a0ef4b0400c8efdb000036cf1f005041109a041200f0c0"
        hex"02007ef1e00210bef24000003f115f000084f2be8d805104d88d80511d188d805d0dd80200570e2600101f1198000253"
        hex"11bf00008113000000130fca02002f0ff3000051103202105b31430000101020000016f075000091109304b086024000"
        hex"00112f8900101e009800025200bf000080020000001097bf04803f13df00902297be001013349400004f31d4";

    function decode(bytes calldata packet) internal pure returns (bytes memory evidence, bytes memory nic) {
        if (packet.length != PACKET_BYTES) revert WrongPacketLength();
        bytes memory program = LAYOUT;
        evidence = new bytes(EVIDENCE_BYTES + NIC_BYTES);
        nic = new bytes(NIC_BYTES);
        assembly ("memory-safe") {
            let base := add(evidence, 32)
            let dst := base
            let src := packet.offset
            // A load ends at the last byte of its five-byte command.
            // Its high 27 bytes are ignored, including the array length.
            let limit := add(program, mload(program))
            for { let p := add(program, 5) } iszero(gt(p, limit)) { p := add(p, 5) } {
                let op := mload(p)
                let n := and(shr(28, op), 0xfff)
                calldatacopy(dst, src, n)
                src := add(src, n)
                dst := add(dst, n)
                n := and(shr(17, op), 0x7ff)
                mcopy(dst, add(base, and(op, 0x1ffff)), n)
                dst := add(dst, n)
            }
            calldatacopy(dst, src, sub(add(packet.offset, packet.length), src))
            mcopy(add(nic, 32), add(base, EVIDENCE_BYTES), NIC_BYTES)
            mstore(evidence, EVIDENCE_BYTES)
        }
    }
}

/// @notice Optional standalone boundary when the caller has limited bytecode room.
contract LinkPacketReader {
    function decode(bytes calldata packet) external pure returns (bytes memory evidence, bytes memory nic) {
        return LinkPacket.decode(packet);
    }
}
