"""Load and normalize clock configuration."""

from __future__ import annotations

import logging
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "display": {
        "width": 480,
        "height": 320,
        "fullscreen": True,
        # Map logical UI onto the LCD (F) portrait framebuffer: 90 or 270 for landscape.
        "rotate": 270,
        # fb1 = RGB565 blit to Waveshare LCD (F) (recommended on OS Lite).
        # kmsdrm = SDL KMS window; auto = try fb1 then kmsdrm.
        "driver": "fb1",
    },
    "appearance": {
        "day": {
            "background": [8, 12, 18],
            "time": [232, 236, 242],
            "date": [140, 156, 176],
            "accent": [90, 140, 180],
        },
        "night": {
            "background": [6, 4, 2],
            "time": [160, 90, 40],
            "date": [100, 55, 28],
            "accent": [80, 40, 16],
        },
    },
    "night_mode": {
        "enabled": True,
        "start": "22:00",
        "end": "07:00",
        "dim_factor": 0.45,
    },
    "backlight": {
        "mode": "waveshare",
        "sysfs_path": "",
        "day_level": 100,
        "night_level": 20,
        "max_value": 100,
    },
    "touch": {
        "peek_seconds": 30,
        # Correct raw touch axes against the panel framebuffer if taps land wrong.
        "swap_xy": False,
        "invert_x": False,
        "invert_y": False,
    },
    "gesture": {
        "enabled": True,
        "corner": "bottom_right",
        "corner_size": 90,
        "hold_seconds": 1.5,
        "tap_window_seconds": 3.0,
        "taps": 3,
        # Countdown before wallet handoff starts.
        "test_screen_seconds": 10,
        # Minutes without touch in wallet mode before returning to the clock.
        "wallet_idle_minutes": 2,
        # false = countdown only (no systemd switch); true = start PiWalletSV.
        "handoff": True,
    },
    "wifi": {
        "gesture_enabled": True,
        "corner": "top_left",
        "interface": "wlan0",
        "on_minutes": 30,
        "status_seconds": 20,
        # Red "Radios On" banner across the top of the clock while Wi‑Fi is up.
        "banner": True,
    },
    "timezone": {
        # Long-press the center of the screen → Region → City scroller.
        "gesture_enabled": True,
        "hold_seconds": 1.5,
        "center_size": 140,
        # How long the confirmation stays up after a successful change.
        "status_seconds": 4,
    },
    "home_timezone": {
        # Short tap bottom-left shows home time; long-press sets it (Region/City).
        "enabled": True,
        "zone": "",
        "corner": "bottom_left",
        "corner_size": 90,
        "hold_seconds": 1.5,
        # How long the home time line stays visible after a short tap.
        "show_seconds": 12,
    },
    "fonts": {
        "time_font": "",
        "date_font": "",
        "time_size": 118,
        "date_size": 28,
        "ampm_size": 36,
    },
    "time_format": {
        "hour": 12,
        "show_seconds": False,
        "date": "%A, %B %-d",
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def parse_hhmm(value: str) -> int:
    """Return minutes since midnight for HH:MM."""
    hours, minutes = value.strip().split(":")
    return int(hours) * 60 + int(minutes)


def normalize_rotate(value: Any) -> int:
    """Accept 0, 90, 180, or 270."""
    try:
        degrees = int(value) % 360
    except (TypeError, ValueError) as exc:
        raise ValueError(f"display.rotate must be 0/90/180/270, got {value!r}") from exc
    if degrees not in (0, 90, 180, 270):
        raise ValueError(f"display.rotate must be 0/90/180/270, got {degrees}")
    return degrees


def map_touch(
    x: float,
    y: float,
    width: int,
    height: int,
    rotate: int,
) -> tuple[float, float]:
    """Map raw panel/fb touch coords into logical (pre-rotate) layout space.

    ``width``/``height`` are the logical UI size. ``x``/``y`` are physical
    framebuffer coordinates (LCD F native is typically 320×480).
    """
    if rotate == 0:
        return x, y
    if rotate == 90:
        # Logical 480×320 drawn with 90° CCW onto 320×480 fb
        return (width - 1) - y, x
    if rotate == 180:
        return (width - 1) - x, (height - 1) - y
    if rotate == 270:
        return y, (height - 1) - x
    return x, y


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    cfg = deepcopy(DEFAULTS)
    if path is None:
        return cfg
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Config not found: {config_path}")
    with config_path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        raise ValueError("Config root must be a mapping")
    merged = _deep_merge(cfg, raw)
    merged["display"]["rotate"] = normalize_rotate(merged["display"].get("rotate", 0))
    merged["night_mode"]["dim_factor"] = normalize_dim_factor(
        merged["night_mode"].get("dim_factor")
    )
    return merged


def normalize_dim_factor(value: Any) -> float:
    """0.0–1.0; accepts a comma decimal ("0,25") since YAML reads that as text."""
    default = DEFAULTS["night_mode"]["dim_factor"]
    try:
        factor = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        log.warning("night_mode.dim_factor %r is not a number; using %s", value, default)
        return default
    return max(0.0, min(1.0, factor))


def is_night(now_minutes: int, start: str, end: str, enabled: bool) -> bool:
    if not enabled:
        return False
    start_m = parse_hhmm(start)
    end_m = parse_hhmm(end)
    if start_m == end_m:
        return True
    if start_m < end_m:
        return start_m <= now_minutes < end_m
    # Spans midnight, e.g. 22:00 → 07:00
    return now_minutes >= start_m or now_minutes < end_m
