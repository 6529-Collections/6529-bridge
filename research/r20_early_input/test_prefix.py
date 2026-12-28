"""Check first construction against all 22 signed links on a sealed native history.

Run as a module with the archive directory to include the signed controls.
The unittest cases also run without any archive.
"""

import argparse
from dataclasses import replace
from pathlib import Path
from unittest import TestCase

from eth_hash.auto import keccak

from finality.codec import hx
from reader.codec import check
from research.r20_compact.replay import evidence
from research.r20_large_input import source as native
from research.r20_wide_input.__main__ import fingerprint

from .prefix import _Available, early_link
from .report import original
from .source import PREVIOUS, SLOTS, shorten

LINKS = {
    256: "3b477ae6e29cf649f2798eade5b701f42ee4cbdcd5743f3f6be6f356d33a01ef",
    1024: "4aad4b5fb241b73ca45566607b95300f875697e31a4d12efbe7e3dceba9b8010",
}


class PrefixControls(TestCase):
    def test_strict_window(self):
        for through in (279, 280, 288, 286.0):
            with self.assertRaises(ValueError):
                early_link(None, 0, 264, through)
        for old, slot in ((5776, 6024), (5736, 5776), (0, 6064)):
            with self.assertRaisesRegex(ValueError, "wrong catch-up route"):
                early_link(None, old, slot, slot + 22)

    def test_bounds_and_lazy_slicing(self):
        # The final frame is inaccessible even though the view advertises it.
        view = _Available(list(range(1, 287)), 280, 287)
        self.assertEqual(len(view), 8)
        self.assertEqual(view[:7], list(range(280, 287)))
        with self.assertRaises(IndexError):
            _ = view[7]


def clip(a, through):
    """Retain only past public rows and material actually available by this slot."""
    return replace(
        a,
        frames=a.frames[:through],
        paths={i: a.paths[i] for i in range(1, through + 1) if i in a.paths},
        final={i: a.final[i] for i in range(2, (through - 16) // 8 + 1)},
        rows={
            native.FIRST + i: a.rows[native.FIRST + i]
            for i in range(through // 288 + 1)
        },
        plans=[],
    )


def _refused(a, old, slot, through, reason):
    try:
        early_link(a, old, slot, through)
    except ValueError as exc:
        check(str(exc) == reason, "wrong refusal: " + str(exc))
    else:
        raise ValueError("accepted unsupported prefix")


def signed_controls(a):
    # First build only from clipped materials. No original warm link, future
    # roster or old terminal opening is supplied to either attempt.
    built = {}
    for slot in SLOTS:
        old = PREVIOUS[slot]
        short = clip(a, slot + 21)
        _refused(short, old, slot, slot + 21, "insufficient same-day support")
        _refused(short, old, slot, slot + 22, "requested prefix unavailable")
        ready = clip(a, slot + 22)
        link, offset, weight = early_link(ready, old, slot, slot + 22)
        check(
            offset == 6
            and len(link[-1]) == 7
            and link[5][8] == ready.paths[slot + 22]["0x0c1a"],
            "wrong prefix endpoint",
        )
        built[slot] = (evidence(link), offset, weight)

    # Only after all 22 constructions, compare with the original full suffix.
    for slot, expected in built.items():
        old = PREVIOUS[slot]
        full = original(a, slot, old)
        baseline, offset, weight = shorten(full, a)
        check((evidence(baseline), offset, weight) == expected, "legacy mismatch")
        # Advertise another frame, but make its state and proofs unusable.
        ready = clip(a, slot + 22)
        ready.frames.append(None)
        again, offset, weight = early_link(ready, old, slot, slot + 23)
        check((evidence(again), offset, weight) == expected, "late read")

    # The last selection also exercises every shorter permitted frame count.
    slot = SLOTS[-1]
    for through in range(slot + 17, slot + 21):
        _refused(
            clip(a, through),
            PREVIOUS[slot],
            slot,
            through,
            "insufficient same-day support",
        )
    digest = fingerprint([hx(keccak(item[0])) for item in built.values()])
    check(digest == LINKS[len(a.rows[native.FIRST])], "changed V33 link digest")
    return {"matching": len(built), "underweightAt21": len(built), "linkHash": digest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seats", type=int, choices=(256, 1024), default=256)
    args = parser.parse_args()
    directory = args.directory.resolve(strict=True)
    native.signed._read(directory, "CLOSED.json", native.pins(args.seats)["closed"])
    print(signed_controls(native.load(directory)))


if __name__ == "__main__":
    main()
