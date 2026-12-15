"""Backlight control for Waveshare / sysfs panels."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

WAVESHARE_CANDIDATES = (
    "/sys/class/backlight/soc:backlight/brightness",
    "/sys/class/backlight/rpi_backlight/brightness",
    "/sys/class/backlight/backlight/brightness",
    "/sys/devices/platform/rpi_backlight/backlight/rpi_backlight/brightness",
    "/proc/brightness",
)


def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


class Backlight:
    def __init__(
        self,
        mode: str = "waveshare",
        sysfs_path: str = "",
        max_value: int = 100,
    ) -> None:
        self.mode = (mode or "none").lower()
        self.max_value = max(1, int(max_value))
        self.path: Optional[Path] = None

        if self.mode == "none":
            return

        if self.mode == "sysfs":
            if sysfs_path:
                candidate = Path(sysfs_path)
                if candidate.exists() and os.access(candidate, os.W_OK):
                    self.path = candidate
                else:
                    log.warning("Backlight sysfs path not writable: %s", sysfs_path)
            return

        if self.mode == "waveshare":
            for raw in WAVESHARE_CANDIDATES:
                candidate = Path(raw)
                try:
                    if candidate.exists() and os.access(candidate, os.W_OK):
                        self.path = candidate
                        log.info("Using backlight at %s", candidate)
                        return
                except OSError:
                    continue
            log.warning(
                "No writable Waveshare backlight found; UI dimming only. "
                "Set backlight.mode to sysfs and backlight.sysfs_path if needed."
            )

    def set_level(self, percent: int) -> None:
        """Set brightness as 0–100 percent of configured max_value."""
        if self.path is None:
            return
        level = _clamp(int(round(percent / 100 * self.max_value)), 0, self.max_value)
        try:
            # Unblank gpio-backlight power when raising level (LCD F).
            bl_power = self.path.parent / "bl_power"
            if level > 0 and bl_power.exists():
                try:
                    bl_power.write_text("0\n", encoding="ascii")
                except OSError:
                    pass
            self.path.write_text(f"{level}\n", encoding="ascii")
        except OSError as exc:
            log.warning("Failed to set backlight %s: %s", self.path, exc)
