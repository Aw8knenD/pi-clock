"""Home timezone persistence and bottom-left tap/hold gesture."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from bedside_clock.gesture import CornerPress
from bedside_clock.home_zone import (
    home_label,
    home_now,
    load_home_zone,
    save_home_zone,
)


class HomeZonePersistTests(unittest.TestCase):
    def test_sidecar_and_config_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "config.yaml"
            cfg.write_text(
                "# demo\nhome_timezone:\n  enabled: true\n  zone: \"\"\n  corner: bottom_left\n",
                encoding="utf-8",
            )
            self.assertEqual(load_home_zone(cfg, ""), "")
            save_home_zone(cfg, "America/Chicago")
            self.assertEqual((root / "home.zone").read_text(encoding="utf-8").strip(), "America/Chicago")
            self.assertIn("zone: America/Chicago", cfg.read_text(encoding="utf-8"))
            self.assertEqual(load_home_zone(cfg, "Europe/London"), "America/Chicago")

    def test_home_now_and_label(self) -> None:
        when = datetime(2026, 6, 15, 18, 0, tzinfo=ZoneInfo("UTC"))
        home = home_now("America/New_York", when)
        assert home is not None
        self.assertEqual(home.hour, 14)
        self.assertEqual(home_label("America/New_York"), "New York")
        self.assertIsNone(home_now(""))
        self.assertIsNone(home_now("Not/ARealZone"))


class CornerPressTests(unittest.TestCase):
    def test_short_tap(self) -> None:
        g = CornerPress("bottom_left", 480, 320, size=90, hold_seconds=1.5)
        g.on_down(20, 300, 0.0)
        self.assertEqual(g.on_up(0.3), "tap")

    def test_long_press(self) -> None:
        g = CornerPress("bottom_left", 480, 320, size=90, hold_seconds=1.5)
        g.on_down(20, 300, 0.0)
        g.tick(1.6)
        self.assertEqual(g.on_up(1.7), "hold")

    def test_drag_out(self) -> None:
        g = CornerPress("bottom_left", 480, 320, size=90, hold_seconds=1.5)
        g.on_down(20, 300, 0.0)
        g.on_move(240, 160, 0.2)
        self.assertIsNone(g.on_up(2.0))


if __name__ == "__main__":
    unittest.main()
