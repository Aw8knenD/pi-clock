"""Wi‑Fi radio state from rfkill sysfs (no hardware required)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bedside_clock.wifi import wifi_radio_on


def make_rfkill(root: Path, name: str, kind: str, soft: str, hard: str = "0") -> None:
    dev = root / name
    dev.mkdir()
    (dev / "type").write_text(kind + "\n")
    (dev / "soft").write_text(soft + "\n")
    (dev / "hard").write_text(hard + "\n")


class WifiRadioTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_no_radio(self) -> None:
        make_rfkill(self.root, "rfkill0", "bluetooth", "0")
        self.assertIsNone(wifi_radio_on(self.root))

    def test_unblocked(self) -> None:
        make_rfkill(self.root, "rfkill0", "bluetooth", "1")
        make_rfkill(self.root, "rfkill1", "wlan", "0")
        self.assertTrue(wifi_radio_on(self.root))

    def test_soft_blocked(self) -> None:
        make_rfkill(self.root, "rfkill1", "wlan", "1")
        self.assertFalse(wifi_radio_on(self.root))

    def test_hard_blocked(self) -> None:
        make_rfkill(self.root, "rfkill1", "wlan", "0", hard="1")
        self.assertFalse(wifi_radio_on(self.root))


if __name__ == "__main__":
    unittest.main()
