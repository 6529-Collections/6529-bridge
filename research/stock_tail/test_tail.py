"""Small in-memory controls. The copied bytes below never authorize a checkpoint."""

import sys
import unittest
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from reader.codec import num
from research.stock_index import Index, Pin
from research.stock_index.ce import block_root
from research.stock_index.index import take
from research.stock_index.tree import Tree
from research.stock_refresh.producer import START, sealed

from . import add_inventory, check_states, domain, extend_index, grow_tree


class Memory:
    def __init__(self, files, name=None):
        self.files = files
        self.name = name

    def __truediv__(self, name):
        return Memory(self.files, name)

    def read_bytes(self):
        if self.name not in self.files:
            raise FileNotFoundError(self.name)
        return self.files[self.name]

    def open(self, mode, *, buffering=-1):
        assert mode == "rb" and buffering in (0, -1)
        return BytesIO(self.files[self.name])


class AppendChecks(unittest.TestCase):
    def test_profile_and_seal(self):
        start = sealed(START)
        domain(start)
        domain(sealed(START + 24), start)
        for pin in (
            Pin(START + 24, "0" * 64),
            Pin(START + 24, sealed(START + 24).tip_sha256, "z"),
            sealed(START + 48),
            start,
        ):
            with self.assertRaises(ValueError):
                domain(pin, start)
        with self.assertRaises(ValueError):
            domain(sealed(START + 24), Pin(START, "0" * 64))

    def test_inventory_rejects_missing_and_changed(self):
        # Height 32 is the first opening on the gapless profile.
        good = {"32.json": b"R", "4.json": b"F", "p4.json": b"P"}

        def scan(files):
            states = {"rows": sha256(), "openings": sha256()}
            rows, names = {}, {}
            add_inventory(Memory(files), states, rows, names, 32, 32)
            self.assertEqual(set(rows), {32})
            self.assertEqual(set(names), {"4.json", "p4.json"})
            return states

        expected = {k + "Sha256": v.hexdigest() for k, v in scan(good).items()}
        for file in good:
            with self.assertRaises(FileNotFoundError):
                scan({k: v for k, v in good.items() if k != file})
            with self.assertRaisesRegex(ValueError, "wrong prefix"):
                check_states(scan({**good, file: b"different"}), expected)

    def test_odd_tree_carry(self):
        leaves = b"".join(sha256(bytes([x])).digest() for x in range(88))
        cold = Tree(leaves)
        for n in (1, 2, 3, 15, 17, 31, 32, 33, 63, 64, 65, 87):
            old = Tree(leaves[: 32 * n])
            follow = grow_tree(old, leaves[32 * n :])
            self.assertEqual(follow.levels, cold.levels)
            self.assertEqual(old.count, n)
            for index in (0, n, 87):
                self.assertEqual(follow.siblings(index, 88), cold.siblings(index, 88))


class SealedBytes(unittest.TestCase):
    def setUp(self):
        if DIRECTORY is None:
            raise unittest.SkipTest("supply the sealed stock Y directory")
        tip = sealed(START).read(DIRECTORY)
        self.files = {}
        states = self.states = {}
        wanted = self.wanted = {"network": tip["network"], "height": 25}
        for name, width in (("offsets", 8), ("slots", 8), ("leaves", 32)):
            with (DIRECTORY / (name + ".bin")).open("rb") as f:
                data = take(f, width * 25)
            self.files[name + ".bin"] = data
            states[name] = sha256(data[:width])
            wanted[name + "Sha256"] = sha256(data).hexdigest()
        with (DIRECTORY / "blocks.bin").open("rb") as f:
            self.frames = []
            for _ in range(25):
                size = take(f, 8)
                self.frames.append(size + take(f, num(size)))
        data = self.files["blocks.bin"] = b"".join(self.frames)
        states["history"] = sha256(self.frames[0])
        wanted.update(
            head="0x" + block_root(self.frames[-1][8:]).hex(),
            packedBytes=len(data),
            historySha256="0x" + sha256(data).hexdigest(),
        )
        prev = {
            "height": 1,
            "head": "0x" + block_root(self.frames[0][8:]).hex(),
            "packedBytes": len(self.frames[0]),
        }
        self.old = Index(
            Memory(self.files),
            None,
            prev,
            self.files["offsets.bin"][:8],
            self.files["slots.bin"][:8],
            sha256(self.frames[0][8:]).digest(),
            len(self.frames[0]),
            Tree(self.files["leaves.bin"][:32]),
        )

    def append(self):
        return extend_index(
            self.old, self.wanted, None, {k: v.copy() for k, v in self.states.items()}
        )

    def test_advance_no_lookahead(self):
        index = self.append()
        self.assertEqual(index.block(25), self.frames[-1][8:])
        self.assertEqual(index.root(25), Tree(self.files["leaves.bin"]).root(25))
        with self.assertRaises(ValueError):
            self.old.block(2)
        with self.assertRaises(ValueError):
            index.slot(26)

    def test_missing_or_reordered(self):
        frames = self.frames
        for altered in (
            frames[:-1],
            frames[:1] + frames[2:4] + frames[1:2] + frames[4:],
            frames[:15] + frames[16:],
        ):
            self.files["blocks.bin"] = b"".join(altered)
            with self.assertRaises(ValueError):
                self.append()

    def test_prior_digest_or_domain(self):
        previous = {k + "Sha256": v.hexdigest() for k, v in self.states.items()}
        check_states(self.states, previous)
        self.states["history"].update(b"changed")
        with self.assertRaises(ValueError):
            check_states(self.states, previous)
        with self.assertRaisesRegex(ValueError, "wrong prefix"):
            self.append()
        self.wanted["network"] = "0x" + "ff" * 32
        with self.assertRaisesRegex(ValueError, "different parent"):
            self.append()

    def test_wrong_parent_and_changed_files(self):
        for name in self.files:
            data = self.files[name]
            self.files[name] = data[:-1] + bytes([data[-1] ^ 1])
            with self.assertRaises(ValueError):
                self.append()
            self.files[name] = data
        self.old.tip["head"] = "0x" + "11" * 32
        with self.assertRaisesRegex(ValueError, "different parent"):
            self.append()


DIRECTORY = None
if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("expected sealed public stock Y directory")
    DIRECTORY = Path(sys.argv[1])
    unittest.main(argv=sys.argv[:1], verbosity=2)
