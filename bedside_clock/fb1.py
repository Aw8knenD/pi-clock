"""RGB565 blit to Waveshare LCD (F) framebuffer (/dev/fb1)."""

from __future__ import annotations

import logging
from pathlib import Path

import pygame

log = logging.getLogger(__name__)


def find_panel_fb() -> Path:
    """Prefer the panel-mipi-dbi fb device (often /dev/fb1)."""
    by_name: list[Path] = []
    for sys_fb in sorted(Path("/sys/class/graphics").glob("fb[0-9]*")):
        name_file = sys_fb / "name"
        try:
            name = name_file.read_text(encoding="ascii", errors="ignore").strip()
        except OSError:
            continue
        if name.startswith("panel-mipi-dbi"):
            dev = Path("/dev") / sys_fb.name
            if dev.exists():
                return dev
            by_name.append(dev)
    for candidate in (Path("/dev/fb1"), Path("/dev/fb0")):
        if candidate.exists():
            log.warning("Using %s (panel name not matched)", candidate)
            return candidate
    raise FileNotFoundError(
        "No panel framebuffer found under /dev/fb*. Is the LCD (F) driver loaded?"
    )


def surface_to_rgb565(surface: pygame.Surface) -> bytes:
    """Pack a pygame surface to little-endian RGB565 (matches Waveshare fb)."""
    rgb = pygame.image.tobytes(surface.convert(24), "RGB")
    out = bytearray(len(rgb) // 3 * 2)
    o = 0
    for i in range(0, len(rgb), 3):
        r, g, b = rgb[i], rgb[i + 1], rgb[i + 2]
        value = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
        out[o] = value & 0xFF
        out[o + 1] = (value >> 8) & 0xFF
        o += 2
    return bytes(out)


def blit_to_fb(surface: pygame.Surface, fb_path: Path) -> None:
    data = surface_to_rgb565(surface)
    with fb_path.open("wb", buffering=0) as handle:
        handle.write(data)
