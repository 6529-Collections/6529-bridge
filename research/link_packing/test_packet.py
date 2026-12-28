"""Regenerate the 02b layout and check the wire bijection using public fixtures."""

import re
from hashlib import sha256
from pathlib import Path
from random import Random
from unittest import TestCase

from eth_abi import decode, encode

from tools.r19.shs_frames import BUNDLE
from tools.r19.shs_links import LINK, RUNS

from .packet import (
    _LAYOUT,
    EVIDENCE_BYTES,
    NIC_BYTES,
    PACKET_BYTES,
    _steps,
    pack,
    unpack,
)

FOLDER = Path(__file__).resolve().parent
FIXTURES = FOLDER.parents[1] / "fixtures/r19/shs"
LINKS = "0978c9d2631d01d9b6c37cff341f33af59b82d08bba7ad8eb4941c579b0647bd"
SUFFIX = "c0579ca504900bbf84c3f9c76c0e182c05aab1aa279e53b55101db731d2bcf8d"
PACKET = "bdff01c0862c731a80ac4754579fd44609b91f5567fd8020cb91550850b4f41b"


def sample():
    links = (FIXTURES / "links-02.abi").read_bytes()
    suffix = (FIXTURES / "suffix-02.abi").read_bytes()
    if sha256(links).hexdigest() != LINKS or sha256(suffix).hexdigest() != SUFFIX:
        raise ValueError("different fixture")
    previous, epochs, cases = decode(RUNS, links)
    if previous[1] != 264 or epochs[1] != 37:
        raise ValueError("different link")
    return cases[1], decode(BUNDLE, suffix)[-1]


def signature_ranges(data):
    """Locate the opaque bytes by ABI offset. No pattern matching inside a signature."""

    def word(i):
        return int.from_bytes(data[i : i + 32], "big")

    (item,) = decode([LINK], data)
    if encode([LINK], [item]) != data:
        raise ValueError("noncanonical ABI")
    # Two 18-word priors, middle, paths, proofs, peaks, then suffix offset.
    suffix = word(0) + word(word(0) + 40 * 32)
    head = suffix + 32
    result = []
    for i, row in enumerate(item[6]):
        frame = head + word(head + 32 * i)
        # Each frame begins with 17 state words, proposer index and opening.
        for field, index in ((19, 3), (20, 4), (22, 6)):
            v = row[index]
            pos = frame + word(frame + field * 32)
            if word(pos) != len(v) or data[pos + 32 : pos + 32 + len(v)] != v:
                raise ValueError("invalid dynamic offset")
            if v:
                result.append((pos + 32, pos + 32 + len(v)))
    return result


def derive(data, opaque):
    """Longest previous nonoverlapping run, at least 8 bytes, latest match wins."""
    prior = []
    cursor = 0
    commands = []
    for end, resume in [*opaque, (len(data), len(data))]:
        pos = cursor
        while pos + 8 <= end:

            def source(length, pos=pos, cursor=cursor):
                needle = data[pos : pos + length]
                for start, stop in [(cursor, pos), *reversed(prior)]:
                    match = data.rfind(needle, start, stop)
                    if match >= 0:
                        return match
                return -1

            offset = source(8)
            if offset < 0:
                pos += 1
                continue
            lo, hi = 8, min(1024, end - pos)
            while lo < hi:
                trial = (lo + hi + 1) // 2
                found = source(trial)
                if found < 0:
                    hi = trial - 1
                else:
                    lo, offset = trial, found
            commands.append((pos, offset, lo))
            pos += lo
        prior.append((cursor, end))
        cursor = resume
    layout = bytearray()
    written = 0
    for dest, src, length in commands:
        literals = dest - written
        if not (0 <= literals < 4096 and 0 <= src < 131072 and src + length <= dest):
            raise ValueError("unrepresentable command")
        layout.extend(((literals << 28) | (length << 17) | src).to_bytes(5, "big"))
        written = dest + length
    return bytes(layout)


class LinkPacketTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence, cls.nic = sample()
        cls.packet = pack(cls.evidence, cls.nic)

    def test_fixture_round_trip(self):
        self.assertEqual(
            (len(self.evidence), len(self.nic)), (EVIDENCE_BYTES, NIC_BYTES)
        )
        self.assertEqual(len(self.packet), PACKET_BYTES)
        self.assertEqual(sha256(self.packet).hexdigest(), PACKET)
        self.assertEqual(unpack(self.packet), (self.evidence, self.nic))

    def test_layout_and_opaque_signatures(self):
        ranges = signature_ranges(self.evidence)
        self.assertEqual([end - start for start, end in ranges], [2264] * 24)
        self.assertEqual(derive(self.evidence + self.nic, ranges), _LAYOUT)
        code = (FOLDER / "LinkPacket.sol").read_text(encoding="utf-8")
        layout = code.split("constant LAYOUT", 1)[1].split(";", 1)[0]
        self.assertEqual(
            bytes.fromhex("".join(re.findall('hex"([0-9a-f]+)"', layout))), _LAYOUT
        )
        literals = []
        stop = end = 0
        for start, consumed, dest, src, size in _steps():
            self.assertLessEqual(src + size, dest)
            for a, b in ranges:
                self.assertTrue(dest + size <= a or dest >= b)
                self.assertTrue(src + size <= a or src >= b)
            literals.append((start, dest, consumed))
            stop = dest + size
            end = consumed + dest - start
        literals.append((stop, EVIDENCE_BYTES + NIC_BYTES, end))
        for a, b in ranges:
            (span,) = [
                off + a - left
                for left, right, off in literals
                if left <= a and b <= right
            ]
            self.assertEqual(self.packet[span : span + b - a], self.evidence[a:b])

    def test_unique_inverse_for_arbitrary_packets(self):
        random = Random(6529)
        for _ in range(16):
            raw = random.randbytes(PACKET_BYTES)
            self.assertEqual(pack(*unpack(raw)), raw)
        for fill in (b"\x00", b"\xff", b"\x9a"):
            self.assertEqual(
                unpack(fill * PACKET_BYTES), (fill * EVIDENCE_BYTES, fill * NIC_BYTES)
            )

    def test_no_silent_truncation(self):
        for raw in (b"", self.packet[:-1], self.packet + b"\x00"):
            with self.assertRaises(ValueError):
                unpack(raw)
        for inputs in (
            (self.evidence[:-1], self.nic),
            (self.evidence, self.nic + b"\x00"),
        ):
            with self.assertRaises(ValueError):
                pack(*inputs)
        for _, _, dest, _, _ in _steps():
            incompatible = bytearray(EVIDENCE_BYTES + NIC_BYTES)
            incompatible[dest] = 1
            with self.assertRaises(ValueError):
                pack(
                    bytes(incompatible[:EVIDENCE_BYTES]),
                    bytes(incompatible[EVIDENCE_BYTES:]),
                )
