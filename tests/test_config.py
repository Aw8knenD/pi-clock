"""Unit tests for night-mode scheduling (no display required)."""

from __future__ import annotations

import unittest
from pathlib import Path

from bedside_clock.config import (
    is_night,
    load_config,
    map_touch,
    normalize_dim_factor,
    normalize_rotate,
    parse_hhmm,
)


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

    def test_dim_factor(self) -> None:
        self.assertEqual(normalize_dim_factor(0.25), 0.25)
        self.assertEqual(normalize_dim_factor("0,25"), 0.25)
        self.assertEqual(normalize_dim_factor(2), 1.0)
        self.assertEqual(normalize_dim_factor("dim"), 0.45)
        self.assertEqual(normalize_dim_factor(None), 0.45)

    def test_load_repo_config(self) -> None:
        root = Path(__file__).resolve().parent.parent
        cfg = load_config(root / "config.yaml")
        self.assertEqual(cfg["display"]["width"], 480)
        self.assertEqual(cfg["display"]["height"], 320)
        self.assertEqual(cfg["display"]["rotate"], 270)
        self.assertEqual(cfg["gesture"]["taps"], 3)
        self.assertTrue(cfg["night_mode"]["enabled"])


class RotateTests(unittest.TestCase):
    def test_normalize_rotate(self) -> None:
        self.assertEqual(normalize_rotate(0), 0)
        self.assertEqual(normalize_rotate(90), 90)
        self.assertEqual(normalize_rotate(180), 180)
        self.assertEqual(normalize_rotate(270), 270)
        self.assertEqual(normalize_rotate("90"), 90)
        with self.assertRaises(ValueError):
            normalize_rotate(45)

    def test_map_touch(self) -> None:
        self.assertEqual(map_touch(0, 0, 480, 320, 0), (0, 0))
        self.assertEqual(map_touch(0, 0, 480, 320, 180), (479, 319))
        self.assertEqual(map_touch(10, 20, 480, 320, 180), (469, 299))
        # 90° CCW: physical (0,0) → logical (479, 0)
        self.assertEqual(map_touch(0, 0, 480, 320, 90), (479, 0))
        self.assertEqual(map_touch(0, 0, 480, 320, 270), (0, 319))


if __name__ == "__main__":
    unittest.main()
