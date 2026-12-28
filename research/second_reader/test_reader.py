"""The second reader against the saved updates, and refusals after small changes."""
import json
import random
import unittest
from unittest.mock import patch

from . import compare, reader as r


class SecondReaderTests(unittest.TestCase):
    def test_every_saved_update(self):
        recorded = json.loads(compare.RECORDED.read_bytes())["terminal"]["publicInput"]
        seen = []
        for profile, route, steps in compare.routes():
            reader = r.Reader(compare.table())
            for step in steps:
                first, last = compare.calls(step)
                window, claim, pins = reader.update(first)
                report, _ = r.abi(("b", "b"), last[4:])
                with self.subTest(profile=profile, route=route, height=window.e):
                    self.assertEqual(compare.differences(claim, report), [])
                    self.assertEqual(window.root.hex(), step["root"].removeprefix("0x"))
                    if window.e == 304:
                        self.assertEqual([f"0x{p:032x}" for p in pins], recorded)
                seen.append(window.e)
        self.assertEqual(sorted(seen), [288] * 2 + [296] * 3 + [304] * 4)

    def test_changed_bytes_never_give_the_same_claim(self):
        rng, steps = random.Random(6529), next(s for _, name, s in compare.routes() if name == "both")
        reader, draws, draw = r.Reader(compare.table()), {}, r.draw

        def cached(epoch, seed):
            if (epoch, seed) not in draws:
                draws[epoch, seed] = draw(epoch, seed)
            return draws[epoch, seed]

        for step in steps:
            first = compare.calls(step)[0]
            shape = (r.INPUT, ["b"], ["w"], "b", "b") if reader.registration is None else (
                "b", ("w",) * 4, "b", "b", "w", "b", "b")
            row = r.abi(shape, first[4:])
            packet = row[1][0] if shape[0] == r.INPUT else row[3]
            window, _, _ = reader.update(first)
            plain, base = r.expand(packet), window.track()
            for at in rng.sample(range(4, len(plain)), 200):
                bad = bytearray(plain)
                bad[at] ^= 1 << rng.randrange(8)
                with patch.object(r, "expand", lambda _: bytes(bad)), patch.object(r, "draw", cached):
                    try:
                        got = r.Window(b"", reader.ctx, reader.pages, reader.seats).track()
                    except (r.Mismatch, ValueError, IndexError, KeyError, OverflowError, StopIteration):
                        continue
                self.assertNotEqual(got, base, (step["height"], at))

    def test_wrong_weight_table_is_refused(self):
        table = bytearray(compare.table())
        table[3] ^= 1
        first = compare.calls(next(s for _, name, s in compare.routes() if name == "both")[0])[0]
        with self.assertRaises(r.Mismatch):
            r.Reader(bytes(table)).update(first)


if __name__ == "__main__":
    unittest.main()
