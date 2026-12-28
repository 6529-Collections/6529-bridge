"""Open trial 01 paths using only the repository's two ABI files."""

from hashlib import sha256
from struct import pack
from unittest import TestCase

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h, hx
from reader.codec import blob, node, num
from .shs_frames import BUNDLE
from .shs_frames_test import row
from .shs_frontier import EMPTY, PREFIX, PREFIX_SHA, append, idle_context, native
from .shs_paths import build
from .shs_prefix import HEAD, LAYOUT


def project(incoming, frames, peaks, batch):
    parent = HEAD
    block = frames[-1][0]
    mix = idle_context(block[422 + 25 * num(block[322:326]):])[96:]
    peaks = list(peaks)
    rows = []
    for frame in batch:
        item = row(frame)
        state, proposer, opening = frame[:3]
        height = state[2]
        key = incoming[proposer][3]
        mix = h("ChainRandaoMix.v1", mix, keccak(opening))
        context = pack(">QQQII", height, state[3], state[4], 20747, 2) + parent + key + mix
        history = append(peaks, height, context)
        item.update(height=height, time_ms=state[3], epoch=state[4], day=20747, rule=2,
                    proposer_id=hx(key), parent=hx(parent), mix=hx(mix), context=hx(context),
                    history=hx(history), history_frontier=hx(native(height, peaks)))
        rows.append(item)
        parent = blob(item["root"])
    return rows


class HistoryPathsTest(TestCase):
    @classmethod
    def setUpClass(cls):
        prefix = PREFIX.read_bytes()
        suffix = PREFIX.with_name("suffix-01.abi").read_bytes()
        assert sha256(prefix).hexdigest() == PREFIX_SHA
        assert sha256(suffix).hexdigest() == "bc0ad9dabad3245bfc006f857675b1043c48089df955cc426dbc565104bc019c"
        _, _, incoming, cls.frames = decode(LAYOUT, prefix)
        _, cls.peaks, cls.batch, _ = decode(BUNDLE, suffix)
        cls.rows = project(incoming, cls.frames, cls.peaks, cls.batch)
        cls.paths = build(cls.frames, cls.rows)

    def check_opening(self, a, e):
        proof = self.paths.path(a, e)
        self.assertEqual(proof[:2], b"\x01\x01")
        self.assertEqual(len(proof), 167 + 32 * proof[166])
        self.assertEqual(proof[130:166], EMPTY + bytes(4))
        context = proof[2:130]
        self.assertEqual(num(context[:8]), a + 1)
        if a < 287:
            parent = self.frames[a][0][60:92]
        else:
            parent = HEAD if a == 287 else blob(self.rows[a - 288]["root"])
        self.assertEqual(context[32:64], parent)

        item = h("TxHistoryLeaf.v2", a + 1, num(context[8:16]), keccak(context), EMPTY, 0)
        width, index, pos = e, a, 167
        while width > 1:
            if (index ^ 1) < width:
                sibling = proof[pos:pos + 32]
                item = node(sibling, item) if index & 1 else node(item, sibling)
                pos += 32
            width, index = (width + 1) // 2, index // 2
        self.assertEqual(pos, len(proof))
        state = self.frames[e - 1][1] if e <= 287 else self.batch[e - 288][0]
        self.assertEqual(h("TxHistory.v2", e, item), state[15])
        return proof

    def test_native_paths(self):
        # SHA-256 from the original native JSON export, including the full
        # CE headers and bodies that were projected out of the ABI fixture.
        expected = {
            (264, 296): "1fe4c390c9c3ab1f08ea46de113aec9411994596022d8ca619b8e1db50071a4a",
            (296, 311): "2628076ea923b09a94f5aab6fa6b07c706a27b3145886254794f0c1f69541a52",
            (304, 311): "b9aa973b6ce7a21c909929993b7fbfec5e1ae23ac67d0850a1bec24f11a84866",
            (287, 296): "3d9a9046a3901df318d8dc36be05826104ec8daf1dd3fc00a258728443957d7b",
        }
        for (a, e), digest in expected.items():
            with self.subTest(a=a, e=e):
                self.assertEqual(sha256(self.check_opening(a, e)).hexdigest(), digest)

    def test_contiguous_frontiers_and_odd_tails(self):
        self.assertEqual(self.paths.frontier(0), [])
        self.assertEqual(self.paths.frontier(287), list(self.peaks))
        for e in range(288, 329):
            peaks = self.paths.frontier(e)
            self.assertEqual(len(peaks), e.bit_count())
            self.assertEqual(hx(native(e, peaks)), self.rows[e - 288]["history_frontier"])
        peaks.clear()
        self.assertEqual(len(self.paths.frontier(328)), 3)
        for e in (1, 256, 287, 288, 296, 311, 328):
            self.check_opening(e - 1, e)
            self.assertEqual(self.paths.path(e, e), b"\x01\x00")

    def test_bounds(self):
        for a, e in [(-1, 1), (1, 0), (4, 3), (287, 329), (329, 329), (True, 5), (0, 4.0)]:
            with self.assertRaises(ValueError):
                self.paths.path(a, e)
        for e in (-1, 329, False):
            with self.assertRaises(ValueError):
                self.paths.frontier(e)

    def test_reject_different_chain(self):
        bad = list(self.frames[0])
        bad[-1] = [(bytes(32), b"tx")]
        with self.assertRaisesRegex(ValueError, "idle"):
            build([bad], [])
        with self.assertRaisesRegex(ValueError, "state clock"):
            build(self.frames[:1] + self.frames[2:3], [])
        altered = list(self.frames[0])
        altered[1] = altered[1][:15] + (bytes(32),) + altered[1][16:]
        with self.assertRaisesRegex(ValueError, "transaction history"):
            build([altered], [])

        first = self.rows[0]
        context = blob(first["context"], 128)
        for change in (dict(parent=hx(bytes(32))), dict(context=hx(context[:32] + bytes(32) + context[64:])),
                       dict(slot=289), dict(time_ms=0), dict(header=hx(bytes(468))),
                       dict(history=hx(bytes(32))), dict(history_frontier=hx(bytes(12))),
                       dict(root=hx(bytes(32))), dict(header_fields_hash=hx(bytes(32))),
                       dict(proofs=dict(first["proofs"], state_commitment=hx(bytes(32))))):
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                build(self.frames, [dict(first, **change)])
        with self.assertRaisesRegex(ValueError, "parent"):
            build(self.frames, [first, dict(self.rows[1], parent=hx(HEAD))])
