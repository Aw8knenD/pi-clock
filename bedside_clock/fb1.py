"""RGB565 blit to Waveshare LCD (F) framebuffer (/dev/fb1)."""

from __future__ import annotations

import logging
from pathlib import Path

import pygame

log = logging.getLogger(__name__)

RGB565_MASKS = (0xF800, 0x07E0, 0x001F, 0)


def find_panel_fb() -> Path:
    """Prefer the panel-mipi-dbi fb device (often /dev/fb1)."""
    for sys_fb in sorted(Path("/sys/class/graphics").glob("fb[0-9]*")):
        try:
            name = (sys_fb / "name").read_text(encoding="ascii", errors="ignore").strip()
        except OSError:
            continue
        if name.startswith("panel-mipi-dbi"):
            dev = Path("/dev") / sys_fb.name
            if dev.exists():
                return dev
    for candidate in (Path("/dev/fb1"), Path("/dev/fb0")):
        if candidate.exists():
            log.warning("Using %s (panel name not matched)", candidate)
            return candidate
    raise FileNotFoundError(
        "No panel framebuffer found under /dev/fb*. Is the LCD (F) driver loaded?"
    )


def surface_to_rgb565(surface: pygame.Surface) -> bytes:
    """Pack a pygame surface to native-endian RGB565 (matches Waveshare fb)."""
    width, height = surface.get_size()
    packed = pygame.Surface((width, height), 0, 16, RGB565_MASKS)
    packed.blit(surface, (0, 0))
    raw = packed.get_buffer().raw
    pitch = packed.get_pitch()
    row = width * 2
    if pitch == row:
        return bytes(raw[: row * height])
    return b"".join(raw[y * pitch : y * pitch + row] for y in range(height))


def blit_to_fb(surface: pygame.Surface, fb_path: Path) -> None:
    data = surface_to_rgb565(surface)
    with fb_path.open("wb", buffering=0) as handle:
        handle.write(data)
