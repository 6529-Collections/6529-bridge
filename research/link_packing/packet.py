"""Fixed-layout transport for the registered 02b Link and NIC byte strings.

The decoder recovers inputs only. Both require their usual native checks.
Signatures are opaque literals. No packet may supply a copy instruction.
"""

EVIDENCE_BYTES = 78_432
NIC_BYTES = 740
PACKET_BYTES = 59_176

# Each 40-bit command has literal length (12), copy length (11), source (17).
# The copy source is relative to the start of the decoded Link. Remaining
# packet bytes after the last command are literals. The map is version-specific.
_LAYOUT = bytes.fromhex(
    "008010000000001e000102103e000000103c0041002036006400403e0040042040009f00004001000200400120020080"
    "010000004001c00600be0020001038008000403e02800412000100020040022004003c042200103e02df00203c04e000"
    "103e04ff00203e042100003e051f00203c056000103e054000103e03df18906e040900001605de008010079602904006"
    "2202004a06620a0104072700801005f100101007ba06004a082206004008e70400b00907001012096000801009710010"
    "10097a00004004a004004809e20810ee0aa700203e0ca000003e05bf000040059e00103e0cff0010100b3100003004e7"
    "00003e0d3f00103e0d5f0080400480000046026000101402b800001a02da00025202ff0000800440000010029f031010"
    "07b20200100972000040098200005a0fa300b012097200303e0d7f0650460f070023ec0da0003010102b01304412480a"
    "104e124300240010e000101a12e1006044154802111013570013f013e00010100ff302905015ef0400ce165700040e16"
    "b900101218c102005018ea06049c19720010121bc10200501bea02011819320020400c670000400c470000400c270600"
    "400d1f00003e0b0000003e04df00103e055f00103e103700103e20bf00103e053f00203c214000103e208000103e057f"
    "0020be026000103a02c00020401f9f04120003400200401e6a00004021e002003e103c00003e23e000107e2361001040"
    "247f00003e211f8da04e237a8d908c235a0000100d9e0200561ce600101e2238000252225f00008023a00000121e8a02"
    "002e0f930000500fd200104e04a000004c390a000014102800001202f700009010330450be21c000103a222000204039"
    "9704120022a002024023c08d80502db88d809c36b8020056372600101e3a980002523abf0000803c0000001238ca0201"
    "d038f30400c83a1b00103a3a8000204050a10412003b0002017e3c2000003e0cfe0000403cfe001042461f8d80504618"
    "8d80505e788d805c4f380200564f8600101e52f8000252531f000080546000001052bf02112c51530020a051eb0400c8"
    "527b00103a52e000203e215f042200536002007e548002003e753f00008254fe00003e763e000084555e8d805067788d"
    "80507fb88d805c707802005670c600101e7438000252745f00008075a0000012726a02012c72930020a0732b0400c873"
    "bb00103a742000203e20df04220074a002017e75c000003e7141000084769e8d805088b88d8050a0f88d805c91b80200"
    "56920600101e9578000252959f00008096e000001293aa02012c93d30020a0946b0400c894fb00103a9560002040053f"
    "04120095e00202403c208d8050a9f88d809c4f1801f058920500101eb6b8000252b6df000080b820000012b4ea0201d0"
    "b5130400c8b63b00103ab6a000203e219f042200b72002017eb8400010c097c08d8050c2388d8050da988d805ccb5802"
    "0056cba600101ecf18000252cf3f000080d080000012cd4a02012acd730030a0ce0b0400c8ce9b00103acf0000204002"
    "df041200cf8002007ed0a00200363a7f000108b8ba000044d19e8d8050e3988d8050fbd88d805cec98020056ece60010"
    "1ef058000252f07f000080f1c0000012ee8a02012ceeb30020a0ef4b0400c8efdb000036cf1f005041109a041200f0c0"
    "02007ef1e00210bef24000003f115f000084f2be8d805104d88d80511d188d805d0dd80200570e2600101f1198000253"
    "11bf00008113000000130fca02002f0ff3000051103202105b31430000101020000016f075000091109304b086024000"
    "00112f8900101e009800025200bf000080020000001097bf04803f13df00902297be001013349400004f31d4"
)


def _steps():
    """Check the layout itself before using it to slice any input."""
    written = consumed = 0
    for i in range(0, len(_LAYOUT), 5):
        code = int.from_bytes(_LAYOUT[i : i + 5], "big")
        literals = code >> 28
        copied = (code >> 17) & 2047
        source = code & 131071
        dest = written + literals
        if not copied or source + copied > dest:
            raise ValueError("copy must refer to fully reconstructed bytes")
        yield written, consumed, dest, source, copied
        written = dest + copied
        consumed += literals
    if (
        len(_LAYOUT) % 5
        or consumed > PACKET_BYTES
        or written + PACKET_BYTES - consumed != EVIDENCE_BYTES + NIC_BYTES
    ):
        raise ValueError("inconsistent layout length")


def pack(evidence: bytes, nic: bytes) -> bytes:
    """Return the unique packet or refuse an incompatible byte relationship."""
    if type(evidence) is not bytes or type(nic) is not bytes:
        raise TypeError("expected byte strings")
    if len(evidence) != EVIDENCE_BYTES or len(nic) != NIC_BYTES:
        raise ValueError("wrong 02b evidence or NIC length")
    data = evidence + nic
    out = bytearray()
    end = 0
    for start, _, dest, src, size in _steps():
        if data[src : src + size] != data[dest : dest + size]:
            raise ValueError(f"incompatible 02b copy at offset {dest}")
        out.extend(data[start:dest])
        end = dest + size
    out.extend(data[end:])
    return bytes(out)


def unpack(packet: bytes) -> tuple[bytes, bytes]:
    """Recover the exact Link and NIC bytes. No ABI or consensus validation."""
    if type(packet) is not bytes:
        raise TypeError("expected packet bytes")
    if len(packet) != PACKET_BYTES:
        raise ValueError("wrong 02b packet length")
    out = bytearray()
    end = 0
    for start, offset, dest, src, size in _steps():
        end = offset + dest - start
        out.extend(packet[offset:end])
        out.extend(out[src : src + size])
    out.extend(packet[end:])
    return bytes(out[:EVIDENCE_BYTES]), bytes(out[EVIDENCE_BYTES:])
