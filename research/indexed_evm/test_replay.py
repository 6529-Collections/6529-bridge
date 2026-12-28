"""Check the portable reader's pin and scratch-directory rules without an EVM."""

import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .replay import HISTORICAL, ROOT, pins, run


class InputTests(unittest.TestCase):
    def test_external_pins_need_the_complete_size_set(self):
        self.assertEqual(pins(None), HISTORICAL)
        fresh = {n: sha256(str(n).encode()).hexdigest() for n in HISTORICAL}
        names = [f"{n}={digest}" for n, digest in fresh.items()]
        self.assertEqual(pins(names[::-1]), fresh)
        for invalid in (
            names[:-1],
            [*names, names[0]],
            [*names[1:], "1000=abc"],
            [*names[1:], "1000=" + "X" * 64],
            [*names[1:], "1001=" + "a" * 64],
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                pins(invalid)

    def test_mismatch_precedes_build_even_if_local_summary_matches(self):
        with TemporaryDirectory() as folder:
            votes = Path(folder)
            work = votes / "new"
            manifest = votes / "public-v2/1000/manifest.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_bytes(b"{}")
            local = sha256(manifest.read_bytes()).hexdigest()
            (votes / "summary.json").write_text(
                '{"1000":"' + local + '"}', encoding="ascii"
            )
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                run(work, votes, votes, pins(None))
            self.assertFalse(work.exists())

    def test_existing_work_is_never_reused(self):
        with TemporaryDirectory() as folder:
            work = Path(folder)
            with self.assertRaisesRegex(ValueError, "fresh scratch"):
                run(work, work, work, pins(None))
            self.assertEqual(list(work.iterdir()), [])

    def test_outputs_stay_outside_checkout(self):
        with self.assertRaisesRegex(ValueError, "outside the checkout"):
            run(ROOT / "ignored-work", ROOT, ROOT, pins(None))
