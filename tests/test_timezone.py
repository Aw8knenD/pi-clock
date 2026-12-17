"""Timezone listing, center long-press, and Region/City picker (no display)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bedside_clock.gesture import CenterLongPress, center_rect
from bedside_clock.timezone import (
    display_city,
    list_zones_from_tree,
    regions_and_cities,
    split_zone,
)
from bedside_clock.tz_picker import TimezonePicker


class ZoneParseTests(unittest.TestCase):
    def test_split_and_display(self) -> None:
        self.assertEqual(split_zone("Europe/London"), ("Europe", "London"))
        self.assertEqual(
            split_zone("America/Argentina/Buenos_Aires"),
            ("America", "Argentina/Buenos_Aires"),
        )
        self.assertEqual(display_city("New_York"), "New York")
        self.assertEqual(display_city("Argentina/Buenos_Aires"), "Argentina / Buenos Aires")

    def test_list_zones_skips_posix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Europe").mkdir()
            (root / "Europe" / "London").write_text("zone")
            (root / "posix" / "Europe").mkdir(parents=True)
            (root / "posix" / "Europe" / "London").write_text("dup")
            (root / "UTC").write_text("utc")  # top-level skipped
            zones = list_zones_from_tree(root)
            self.assertEqual(zones, ["Europe/London"])
            grouped = regions_and_cities(zones)
            self.assertEqual(list(grouped.keys()), ["Europe"])
            self.assertEqual(grouped["Europe"], ["Europe/London"])


class CenterLongPressTests(unittest.TestCase):
    def test_center_rect(self) -> None:
        self.assertEqual(center_rect(140, 480, 320), (170, 90, 310, 230))

    def test_hold_and_release_fires(self) -> None:
        g = CenterLongPress(480, 320, size=140, hold_seconds=1.5)
        g.on_down(240, 160, 0.0)
        g.tick(1.6)
        self.assertEqual(g.state, g.HELD)
        self.assertTrue(g.on_up(1.7))
        self.assertEqual(g.state, g.IDLE)

    def test_short_press_does_not_fire(self) -> None:
        g = CenterLongPress(480, 320, size=140, hold_seconds=1.5)
        g.on_down(240, 160, 0.0)
        self.assertFalse(g.on_up(0.4))

    def test_drag_out_cancels(self) -> None:
        g = CenterLongPress(480, 320, size=140, hold_seconds=1.5)
        g.on_down(240, 160, 0.0)
        g.on_move(10, 10, 0.5)
        self.assertEqual(g.state, g.IDLE)
        self.assertFalse(g.on_up(2.0))


class PickerTests(unittest.TestCase):
    def setUp(self) -> None:
        zones = [
            "America/Chicago",
            "America/New_York",
            "Europe/London",
            "Europe/Paris",
        ]
        self.picker = TimezonePicker.from_zones(480, 320, zones, "Europe/London")

    def test_region_then_city_apply(self) -> None:
        p = self.picker
        # Tap first visible region row (America is index 0).
        y = p.list_top + p.row_height // 2
        p.on_down(100, y)
        self.assertEqual(p.on_up(100, y), "select")
        self.assertEqual(p.phase, "city")
        self.assertEqual(p.region, "America")
        # Tap New York (second city)
        y2 = p.list_top + p.row_height + p.row_height // 2
        p.on_down(100, y2)
        self.assertEqual(p.on_up(100, y2), "apply")
        self.assertEqual(p.selected_zone, "America/New_York")
        self.assertEqual(p.phase, "applying")

    def test_cancel_and_back(self) -> None:
        p = self.picker
        y = p.list_top + p.row_height // 2
        p.on_down(100, y)
        p.on_up(100, y)
        foot_y = p.list_bottom + 10
        p.on_down(100, foot_y)
        self.assertEqual(p.on_up(100, foot_y), "back")
        self.assertEqual(p.phase, "region")
        p.on_down(100, foot_y)
        self.assertEqual(p.on_up(100, foot_y), "cancel")

    def test_scroll_does_not_select(self) -> None:
        p = self.picker
        y = p.list_top + 20
        p.on_down(100, y)
        p.on_move(100, y - 40)
        self.assertIsNone(p.on_up(100, y - 40))
        self.assertEqual(p.phase, "region")


if __name__ == "__main__":
    unittest.main()
