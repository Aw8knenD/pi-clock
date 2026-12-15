"""Pygame fullscreen bedside clock."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pygame

from bedside_clock.backlight import Backlight
from bedside_clock.config import is_night, load_config, map_touch, normalize_rotate
from bedside_clock.fb1 import blit_to_fb, find_panel_fb
from bedside_clock.touch_linux import TouchTapReader

log = logging.getLogger(__name__)

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
)


def _color(rgb: list[int] | tuple[int, ...], factor: float = 1.0) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(c * factor))) for c in rgb)  # type: ignore[return-value]


def _load_font(preferred: str, size: int) -> pygame.font.Font:
    paths: list[str] = []
    if preferred:
        paths.append(preferred)
    paths.extend(FONT_CANDIDATES)
    for path in paths:
        if path and Path(path).is_file():
            try:
                return pygame.font.Font(path, size)
            except pygame.error:
                continue
    return pygame.font.Font(None, size)


def _strftime_safe(dt: datetime, fmt: str) -> str:
    """strftime with Linux %-d / %-m fallbacks for other platforms."""
    try:
        return dt.strftime(fmt)
    except ValueError:
        safe = fmt.replace("%-d", "%d").replace("%-m", "%m").replace("%-H", "%H")
        return dt.strftime(safe)


class BedsideClock:
    def __init__(self, config: dict[str, Any]) -> None:
        self.cfg = config
        display = config["display"]
        self.width = int(display["width"])
        self.height = int(display["height"])
        self.fullscreen = bool(display["fullscreen"])
        self.fps = max(1, int(display["fps"]))
        self.rotate = normalize_rotate(display.get("rotate", 0))
        self.driver = str(display.get("driver", "fb1")).lower()

        bl = config["backlight"]
        self.backlight = Backlight(
            mode=bl.get("mode", "none"),
            sysfs_path=bl.get("sysfs_path", "") or "",
            max_value=int(bl.get("max_value", 100)),
        )
        self.day_level = int(bl.get("day_level", 100))
        self.night_level = int(bl.get("night_level", 20))

        touch = config["touch"]
        self.peek_seconds = max(0, int(touch.get("peek_seconds", 30)))
        self.peek_until = 0.0

        self._last_second = -1
        self._was_night: bool | None = None
        self._peeking = False
        self.fb_path: Path | None = None
        self.touch_reader: TouchTapReader | None = None
        self.screen: pygame.Surface | None = None

        self._init_display()
        # Draw upright into canvas; rotate onto the panel for stand orientation.
        self.canvas = pygame.Surface((self.width, self.height))
        self.clock = pygame.time.Clock()
        if self.rotate:
            log.info("Display rotate=%s° (stand orientation)", self.rotate)

        fonts = config["fonts"]
        self.time_font = _load_font(fonts.get("time_font", ""), int(fonts["time_size"]))
        self.date_font = _load_font(fonts.get("date_font", "") or fonts.get("time_font", ""), int(fonts["date_size"]))
        self.ampm_font = _load_font(fonts.get("date_font", "") or fonts.get("time_font", ""), int(fonts["ampm_size"]))

    def _init_display(self) -> None:
        """Open kmsdrm window or software+fb1 path (LCD F on Lite)."""
        if self.driver in ("fb1", "framebuffer", "auto"):
            try:
                self.fb_path = find_panel_fb()
                os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
                os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
                pygame.init()
                pygame.display.set_mode((1, 1))
                self.touch_reader = TouchTapReader()
                log.info("Display driver=fb1 path=%s", self.fb_path)
                return
            except Exception as exc:
                if self.driver != "auto":
                    raise RuntimeError(
                        f"fb1 display init failed: {exc}. "
                        "Is /dev/fb1 present and panel-on.sh run?"
                    ) from exc
                log.warning("fb1 init failed (%s); trying kmsdrm", exc)

        os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        pygame.init()
        flags = pygame.FULLSCREEN if self.fullscreen else 0
        try:
            self.screen = pygame.display.set_mode((self.width, self.height), flags)
        except pygame.error as exc:
            raise RuntimeError(
                f"kmsdrm set_mode failed: {exc}. Try display.driver: fb1 in config.yaml"
            ) from exc
        pygame.mouse.set_visible(False)
        pygame.display.set_caption("Bedside Clock")
        self.driver = "kmsdrm"
        log.info("Display driver=kmsdrm %sx%s", self.width, self.height)

    def _night_active(self, now: datetime) -> bool:
        night = self.cfg["night_mode"]
        minutes = now.hour * 60 + now.minute
        return is_night(
            minutes,
            night["start"],
            night["end"],
            bool(night.get("enabled", True)),
        )

    def _peeking_now(self) -> bool:
        return self.peek_seconds > 0 and time.monotonic() < self.peek_until

    def _palette(self, night: bool, peeking: bool) -> dict[str, tuple[int, int, int]]:
        appearance = self.cfg["appearance"]
        use_night = night and not peeking
        theme = appearance["night" if use_night else "day"]
        factor = 1.0
        if use_night:
            factor = float(self.cfg["night_mode"].get("dim_factor", 0.45))
        return {
            "background": _color(theme["background"]),
            "time": _color(theme["time"], factor),
            "date": _color(theme["date"], factor),
            "accent": _color(theme["accent"], factor),
        }

    def _apply_backlight(self, night: bool, peeking: bool) -> None:
        level = self.day_level if (not night or peeking) else self.night_level
        self.backlight.set_level(level)

    def _format_time(self, now: datetime) -> tuple[str, str]:
        fmt = self.cfg["time_format"]
        hour_mode = int(fmt.get("hour", 12))
        show_seconds = bool(fmt.get("show_seconds", False))
        if hour_mode == 24:
            pattern = "%H:%M:%S" if show_seconds else "%H:%M"
            return now.strftime(pattern), ""
        pattern = "%I:%M:%S" if show_seconds else "%I:%M"
        # Drop leading zero on hour for a cleaner bedside look
        time_str = now.strftime(pattern).lstrip("0")
        ampm = now.strftime("%p")
        return time_str, ampm

    def _draw(self, now: datetime) -> None:
        night = self._night_active(now)
        peeking = self._peeking_now()
        if night != self._was_night or peeking != self._peeking:
            self._apply_backlight(night, peeking)
            self._was_night = night
            self._peeking = peeking

        colors = self._palette(night, peeking)
        self.canvas.fill(colors["background"])

        time_str, ampm = self._format_time(now)
        date_fmt = self.cfg["time_format"].get("date", "%A, %B %-d")
        date_str = _strftime_safe(now, date_fmt)

        time_surf = self.time_font.render(time_str, True, colors["time"])
        date_surf = self.date_font.render(date_str, True, colors["date"])

        # Vertical layout for 320×480 portrait (LCD F native) or 480×320 landscape
        cx = self.width // 2
        time_rect = time_surf.get_rect(center=(cx, int(self.height * 0.42)))
        self.canvas.blit(time_surf, time_rect)

        if ampm:
            ampm_surf = self.ampm_font.render(ampm, True, colors["accent"])
            ampm_rect = ampm_surf.get_rect(
                midleft=(time_rect.right + 8, time_rect.centery + 14)
            )
            # Keep AM/PM on-screen on the narrow 320px portrait width
            if ampm_rect.right > self.width - 6:
                ampm_rect = ampm_surf.get_rect(
                    midtop=(cx, time_rect.bottom + 4)
                )
            self.canvas.blit(ampm_surf, ampm_rect)

        date_rect = date_surf.get_rect(center=(cx, int(self.height * 0.68)))
        self.canvas.blit(date_surf, date_rect)

        # Subtle baseline accent under the date
        line_y = date_rect.bottom + 10
        line_w = min(self.width // 3, date_rect.width)
        pygame.draw.line(
            self.canvas,
            colors["accent"],
            (cx - line_w // 2, line_y),
            (cx + line_w // 2, line_y),
            2,
        )

        frame = self.canvas
        if self.rotate:
            # pygame rotates counter-clockwise; 90/270 turn landscape UI into 320×480 fb
            frame = pygame.transform.rotate(self.canvas, self.rotate)

        if self.fb_path is not None:
            blit_to_fb(frame, self.fb_path)
        elif self.screen is not None:
            self.screen.blit(frame, (0, 0))
            pygame.display.flip()

    def _touch_pos(self, event: pygame.event.Event) -> tuple[float, float] | None:
        if event.type == pygame.MOUSEBUTTONDOWN:
            x, y = float(event.pos[0]), float(event.pos[1])
        elif event.type == pygame.FINGERDOWN:
            x = float(event.x) * self.width
            y = float(event.y) * self.height
        else:
            return None
        return map_touch(x, y, self.width, self.height, self.rotate)

    def _note_tap(self) -> None:
        if self.peek_seconds > 0:
            self.peek_until = time.monotonic() + self.peek_seconds
            self._peeking = False

    def _handle_events(self) -> bool:
        """Return False to quit."""
        if self.touch_reader is not None and self.touch_reader.poll():
            self._note_tap()

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    return False
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.FINGERDOWN):
                _ = self._touch_pos(event)
                self._note_tap()
        return True

    def run(self) -> int:
        self._apply_backlight(False, False)
        running = True
        try:
            while running:
                running = self._handle_events()
                now = datetime.now()
                second = now.second
                peeking = self._peeking_now()
                if second != self._last_second or peeking != self._peeking:
                    self._draw(now)
                    self._last_second = second
                self.clock.tick(self.fps)
        finally:
            if self.touch_reader is not None:
                self.touch_reader.close()
            pygame.quit()
        return 0


def default_config_path() -> Path:
    env = os.environ.get("BEDSIDE_CLOCK_CONFIG")
    if env:
        return Path(env)
    here = Path(__file__).resolve().parent.parent
    return here / "config.yaml"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bedside clock for Waveshare 3.5″ LCD")
    parser.add_argument(
        "-c",
        "--config",
        type=Path,
        default=None,
        help="Path to config.yaml (default: repo config.yaml or $BEDSIDE_CLOCK_CONFIG)",
    )
    parser.add_argument(
        "--windowed",
        action="store_true",
        help="Force windowed mode for desktop testing",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Debug logging",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    config_path = args.config or default_config_path()
    config = load_config(config_path)
    if args.windowed:
        config["display"]["fullscreen"] = False

    # Allow headless CI / SSH smoke without a real display
    if os.environ.get("SDL_VIDEODRIVER") == "dummy":
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        config["display"]["fullscreen"] = False

    app = BedsideClock(config)
    return app.run()


if __name__ == "__main__":
    sys.exit(main())
