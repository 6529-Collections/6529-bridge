"""Portable schedule controls. The signed checks run with the module's --controls flag."""

from unittest import TestCase

from .prefix import ANCHOR, END, START, _window
from .report import FIXES, schedules


class Routine(TestCase):
    def test_shifts_preserve_fixes(self):
        for route in schedules().values():
            self.assertEqual(route[-1], END)
            self.assertEqual(tuple(s for s in route if s in FIXES), FIXES)
            old = ANCHOR
            for s in route:
                self.assertEqual(_window(old, s, s + 22), s // 288 * 288 - 24)
                old = s

    def test_schedules(self):
        routes = schedules()
        self.assertEqual(routes["idle"], (5736, 6024, 6064))
        self.assertEqual(routes["delayed"], (5568, 5736, 6024, 6064))
        self.assertEqual(routes["every24"][:2], (5472, 5496))
        self.assertEqual(routes["every48"][:2], (5496, 5544))
        self.assertEqual(routes["shift8"][:2], (5480, 5504))
        self.assertEqual(routes["shift16"][:2], (5488, 5512))
        self.assertEqual(routes["skip"][:2], (5472, 5520))

    def test_activation_limits(self):
        for old in (5448, 5736):
            for offset in (248, 256):
                slot = old + 24 + offset
                with self.assertRaisesRegex(ValueError, "straddles fix"):
                    _window(old, slot, slot + 22)
            for offset in (272, 280):
                slot = old + 24 + offset
                with self.assertRaisesRegex(ValueError, "crosses day"):
                    _window(old, slot, slot + 22)
        with self.assertRaisesRegex(ValueError, "missing prior handover"):
            _window(START, 5760, 5782)

    def test_support_and_spacing_limits(self):
        for n in range(17, 24):
            self.assertEqual(_window(ANCHOR, START, START + n), ANCHOR)
        for n in (16, 24):
            with self.assertRaisesRegex(ValueError, "support window"):
                _window(ANCHOR, START, START + n)
        for old, slot in (
            (5440, 5472),
            (5472, 5488),
            (5472, 5505),
            (6024, 6072),
            (5472, 5496.0),
        ):
            with self.assertRaises(ValueError):
                _window(old, slot, slot + 22)
