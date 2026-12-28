"""Small format tests. The toy frames have no valid native signatures."""

import json
import unittest
from hashlib import sha256
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory

from eth_abi import encode
from eth_hash.auto import keccak

from tools.r19 import compact
from tools.r19.native_relay import STATE

from . import Index, Pin
from .ce import BODY, CONTEXT, HEADER, block_root, context
from .tree import Tree

ZERO = bytes(32)
NETWORK = b"N" * 32


def fixture(directory):
    """Use the existing builder to produce the state root for each test prefix."""
    (directory / "tips").mkdir()
    rows = {}
    ref = compact.Builder.__new__(compact.Builder)
    ref.row = rows.__getitem__
    ref.levels, ref.count = [], 0
    genesis = parent = b"A" * 32
    pins = []
    chunks = {k: bytearray() for k in ("leaves", "slots", "offsets", "blocks")}
    for height in range(1, 34):
        s = height + height // 5
        t = 20746 * 86400000 + s * 30000
        c = pack(">QQQII", s, t, s // 8, 20746, 1) + parent + ZERO * 2
        r = rows[height] = {
            "height": height,
            "context": compact.hx(c),
            "sections": [],
            "txs": [],
            "timeMs": t,
        }
        chunks["leaves"].extend(compact.leaf(r))
        chunks["slots"].extend(pack(">Q", s))
        chunks["offsets"].extend(pack(">Q", len(chunks["blocks"])))
        # Recompute from all leaves with odd carries, without the index.
        layer = [compact.leaf(x) for x in rows.values()]
        while len(layer) > 1:
            pairs = [
                compact.tag("MerkleNode", layer[i], layer[i + 1])
                for i in range(0, len(layer) - 1, 2)
            ]
            layer = pairs + layer[len(pairs) * 2 :]
        acc = keccak(keccak(b"6529.TxHistory.v2") + compact.word(height) + layer[0])
        state = encode(
            ["bytes32", STATE],
            [
                keccak(b"6529.State.v2"),
                (NETWORK, 1, height, t, s // 8, *([ZERO] * 8), 0, ZERO, acc, ZERO),
            ],
        )
        r["state"] = compact.hx(state)
        body = BODY + pack(">I", 1) + CONTEXT + c
        block = (
            HEADER
            + NETWORK
            + pack(">IQQ", 1, s, height)
            + parent
            + ZERO * 4
            + keccak(state)
            + ZERO * 2
            + pack(">IHI", len(body), 1, 0)
            + ZERO * 3
            + body
        )
        parent = block_root(block)
        chunks["blocks"].extend(pack(">Q", len(block)) + block)
        if height in (12, 33):
            tip = {
                "slot": s,
                "height": height,
                "slotMs": 30000,
                "head": compact.hx(parent),
                "network": compact.hx(NETWORK),
                "genesisRoot": compact.hx(genesis),
                "historySha256": "0x" + sha256(chunks["blocks"]).hexdigest(),
            }
            tip.update(
                {
                    k + "Sha256": sha256(chunks[k]).hexdigest()
                    for k in ("slots", "offsets", "leaves")
                }
            )
            payload = json.dumps(tip).encode()
            (directory / "tips" / f"{s}.json").write_bytes(payload)
            pins.append(Pin(s, sha256(payload).hexdigest()))
    for k, data in chunks.items():
        (directory / (k + ".bin")).write_bytes(data)
    return ref, pins


class IndexTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ref, (self.first, self.last) = fixture(self.root)
        self.idx = Index.open(self.root, self.last, earlier=[self.first])

    def test_arbitrary_prefixes_and_skips(self):
        idx = self.idx
        self.assertEqual(
            (idx.at_or_before(0), idx.at_or_before(5), idx.slot(5)), (0, 4, 6)
        )
        early = Index.open(self.root, self.first)
        for end in range(idx.height, 0, -1):
            for start in range(end):
                expected = self.ref.history(start, end)
                self.assertEqual(
                    idx.history_for(start, end, self.ref.row(end)["state"]), expected
                )
                if end <= early.height:
                    self.assertEqual(early.history(start, end), expected)

    def test_saved_snapshot(self):
        path = self.root / "index"
        digest = self.idx.save(path)
        other = Index.load(self.root, self.last, path, digest)
        self.assertEqual(other.history(7, 32), self.ref.history(7, 32))
        with self.assertRaises(FileExistsError):
            self.idx.save(path)
        with self.assertRaisesRegex(ValueError, "index identity"):
            Index.load(self.root, self.first, path, digest)
        with path.open("ab") as f:
            f.write(bytes(1))
        with self.assertRaisesRegex(ValueError, "index digest"):
            Index.load(self.root, self.last, path, digest)
        with (self.root / "blocks.bin").open("r+b") as f:
            f.seek(20)
            f.write(b"!")
        with self.assertRaisesRegex(ValueError, "changed block"):
            other.history(0, 32)

    def test_noncanonical_offset(self):
        path = self.root / "offsets.bin"
        data = bytes([1]) + path.read_bytes()[1:]
        path.write_bytes(data)
        meta = self.last.read(self.root)
        meta["offsetsSha256"] = sha256(data).hexdigest()
        changed = json.dumps(meta).encode()
        (self.root / "tips" / f"{self.last.slot}.json").write_bytes(changed)
        with self.assertRaisesRegex(ValueError, "noncanonical offset"):
            Index.open(self.root, Pin(self.last.slot, sha256(changed).hexdigest()))

    def test_chain_of_prefixes(self):
        tip = self.first.read(self.root)
        tip["historySha256"] = compact.hx(ZERO)
        data = json.dumps(tip).encode()
        (self.root / "tips" / f"{self.first.slot}.json").write_bytes(data)
        wrong = Pin(self.first.slot, sha256(data).hexdigest())
        with self.assertRaisesRegex(ValueError, "signed prefix"):
            Index.open(self.root, self.last, earlier=(wrong,))

    def test_input_manifests(self):
        tip = self.last.read(self.root)
        tip["name"] = "stock6529y"
        start = {k: tip[k] for k in ("name", "genesisRoot", "network", "slotMs")}
        bootstrap = json.dumps({**start, "testOnly": True}).encode()
        tip["bootstrapSha256"] = sha256(bootstrap).hexdigest()
        inputs = json.dumps(
            {**start, "files": {"BOOTSTRAP.json": tip["bootstrapSha256"]}}
        ).encode()
        tip["inputsSha256"] = sha256(inputs).hexdigest()
        data = json.dumps(tip).encode()
        (self.root / "tips" / f"{self.last.slot}.json").write_bytes(data)
        (self.root / "INPUTS.json").write_bytes(inputs)
        (self.root / "BOOTSTRAP.json").write_bytes(bootstrap)
        pin = Pin(self.last.slot, sha256(data).hexdigest())
        with self.assertRaisesRegex(ValueError, "different preselected stock inputs"):
            Index.open(self.root, pin)
        (self.root / "INPUTS.json").write_bytes(inputs + b" ")
        with self.assertRaisesRegex(ValueError, "different input manifest"):
            Index.open(self.root, pin)

    def test_bad_inputs(self):
        with self.assertRaisesRegex(ValueError, "different stock profile"):
            Index.open(
                self.root, Pin(self.first.slot, self.first.tip_sha256, profile="z")
            )
        with self.assertRaisesRegex(ValueError, "unrecognized stock profile"):
            Pin(self.first.slot, self.first.tip_sha256, profile="unknown")
        with self.assertRaisesRegex(ValueError, "transaction history"):
            self.idx.history(12, 24, ZERO)
        with self.assertRaisesRegex(ValueError, "state commitment"):
            self.idx.history_for(8, 13, self.ref.row(12)["state"])
        for start, end in ((-1, 3), (1, 1), (1, 34), (False, 2), (0, True)):
            with self.assertRaisesRegex(ValueError, "invalid history"):
                self.idx.history(start, end)
        with self.assertRaisesRegex(ValueError, "slot outside prefix"):
            self.idx.at_or_before(40)
        with self.assertRaisesRegex(ValueError, "sealed tip"):
            Index.open(self.root, Pin(self.last.slot, "0" * 64))
        with self.assertRaisesRegex(ValueError, "unordered tips"):
            Index.open(self.root, self.first, earlier=[self.last])
        with self.assertRaisesRegex(ValueError, "incomplete leaf"):
            Tree(bytes(31))

    def test_no_implicit_empty_txs(self):
        b = bytearray(self.idx.block(1))
        b.extend(pack(">HII", 6, 1, 1) + b"x")
        b[316:320] = pack(">I", len(b) - 422)
        b[426:430] = pack(">I", 2)
        with self.assertRaisesRegex(ValueError, "unsupported TXS"):
            context(b, 1)
