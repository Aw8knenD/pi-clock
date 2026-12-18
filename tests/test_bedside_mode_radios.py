"""Bluetooth rfkill checks used by wallet handoff (no real radio required)."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bedside-mode"


def make_rfkill(root: Path, name: str, kind: str, soft: str, hard: str = "0") -> None:
    dev = root / name
    dev.mkdir()
    (dev / "type").write_text(kind + "\n")
    (dev / "soft").write_text(soft + "\n")
    (dev / "hard").write_text(hard + "\n")


def bluetooth_blocked(root: Path) -> bool:
    result = subprocess.run(
        [
            "sh",
            "-c",
            'BEDSIDE_MODE_LIB=1 . "$1"; bluetooth_blocked',
            "sh",
            str(SCRIPT),
        ],
        env={"BEDSIDE_RFKILL_ROOT": str(root), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode not in (0, 1):
        raise AssertionError(result.stderr or result.stdout or "helper failed")
    return result.returncode == 0


class BluetoothBlockedTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_no_bluetooth_device_counts_as_off(self) -> None:
        make_rfkill(self.root, "rfkill0", "wlan", "0")
        self.assertTrue(bluetooth_blocked(self.root))

    def test_unblocked_bluetooth_is_not_off(self) -> None:
        make_rfkill(self.root, "rfkill0", "bluetooth", "0")
        self.assertFalse(bluetooth_blocked(self.root))

    def test_soft_blocked_bluetooth_is_off(self) -> None:
        make_rfkill(self.root, "rfkill0", "wlan", "0")
        make_rfkill(self.root, "rfkill1", "bluetooth", "1")
        self.assertTrue(bluetooth_blocked(self.root))

    def test_hard_blocked_bluetooth_is_off(self) -> None:
        make_rfkill(self.root, "rfkill1", "bluetooth", "0", hard="1")
        self.assertTrue(bluetooth_blocked(self.root))

    def test_one_open_bluetooth_device_fails(self) -> None:
        make_rfkill(self.root, "rfkill0", "bluetooth", "1")
        make_rfkill(self.root, "rfkill1", "bluetooth", "0")
        self.assertFalse(bluetooth_blocked(self.root))


if __name__ == "__main__":
    unittest.main()
