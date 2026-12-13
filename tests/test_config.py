"""Unit tests for night-mode scheduling (no display required)."""

from __future__ import annotations

import unittest
from pathlib import Path

from bedside_clock.config import is_night, load_config, parse_hhmm


class NightModeTests(unittest.TestCase):
    def test_parse_hhmm(self) -> None:
        self.assertEqual(parse_hhmm("00:00"), 0)
        self.assertEqual(parse_hhmm("07:00"), 7 * 60)
        self.assertEqual(parse_hhmm("22:30"), 22 * 60 + 30)

    def test_span_midnight(self) -> None:
        self.assertTrue(is_night(23 * 60, "22:00", "07:00", True))
        self.assertTrue(is_night(0, "22:00", "07:00", True))
        self.assertTrue(is_night(6 * 60 + 59, "22:00", "07:00", True))
        self.assertFalse(is_night(7 * 60, "22:00", "07:00", True))
        self.assertFalse(is_night(12 * 60, "22:00", "07:00", True))
        self.assertFalse(is_night(21 * 60 + 59, "22:00", "07:00", True))

    def test_same_day_window(self) -> None:
        self.assertTrue(is_night(14 * 60, "13:00", "15:00", True))
        self.assertFalse(is_night(12 * 60, "13:00", "15:00", True))
        self.assertFalse(is_night(15 * 60, "13:00", "15:00", True))

    def test_disabled(self) -> None:
        self.assertFalse(is_night(23 * 60, "22:00", "07:00", False))

    def test_load_repo_config(self) -> None:
        root = Path(__file__).resolve().parent.parent
        cfg = load_config(root / "config.yaml")
        self.assertEqual(cfg["display"]["width"], 480)
        self.assertEqual(cfg["display"]["height"], 320)
        self.assertTrue(cfg["night_mode"]["enabled"])


if __name__ == "__main__":
    unittest.main()
