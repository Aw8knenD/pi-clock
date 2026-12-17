"""Pygame fullscreen bedside clock."""

from __future__ import annotations

import argparse
import logging
import math
import os
import socket
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pygame

from bedside_clock.backlight import Backlight
from bedside_clock.config import is_night, load_config, map_touch, normalize_rotate
from bedside_clock.fb1 import blit_to_fb, find_panel_fb
from bedside_clock.gesture import CenterLongPress, CornerGesture, CornerPress, GestureConfig
from bedside_clock.handoff import last_error, switch_to_wallet
from bedside_clock.home_zone import home_label, home_now, load_home_zone, save_home_zone
from bedside_clock.timezone import TimezoneControl, display_zone, split_zone
from bedside_clock.touch_linux import TouchReader
from bedside_clock.tz_picker import TimezonePicker
from bedside_clock.wifi import WifiControl

log = logging.getLogger(__name__)

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
)

# Touch is polled faster than the clock redraws so taps and holds are timed well.
POLL_HZ = 30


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
    def __init__(self, config: dict[str, Any], config_path: Path | None = None) -> None:
        self.cfg = config
        self.config_path = Path(config_path) if config_path else None
        display = config["display"]
        self.width = int(display["width"])
        self.height = int(display["height"])
        self.fullscreen = bool(display["fullscreen"])
        self.rotate = normalize_rotate(display.get("rotate", 0))
        self.driver = str(display.get("driver", "fb1")).lower()
        if self.rotate in (90, 270):
            self.fb_size = (self.height, self.width)
        else:
            self.fb_size = (self.width, self.height)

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

        gesture_cfg = config["gesture"]
        self.gestures: dict[str, CornerGesture] = {}
        if bool(gesture_cfg.get("enabled", True)):
            self.gestures["mode"] = CornerGesture(
                GestureConfig.from_dict(gesture_cfg), self.width, self.height
            )
        self.test_screen_seconds = float(gesture_cfg.get("test_screen_seconds", 10))
        self.wallet_idle_minutes = max(1, int(gesture_cfg.get("wallet_idle_minutes", 5)))
        self.handoff_enabled = bool(gesture_cfg.get("handoff", True))
        log.info(
            "Gesture: countdown=%ss wallet_idle=%smin handoff=%s",
            self.test_screen_seconds,
            self.wallet_idle_minutes,
            self.handoff_enabled,
        )
        self.mode = "clock"
        self.test_until = 0.0
        self.handoff_error = ""
        self.handoff_error_until = 0.0
        prior = last_error(consume=True)
        if prior:
            log.warning("Previous wallet handoff error: %s", prior)
            self.handoff_error = prior
            self.mode = "handoff_error"
            self.handoff_error_until = time.monotonic() + 12.0

        wifi_cfg = config["wifi"]
        self.wifi = WifiControl(str(wifi_cfg.get("interface", "wlan0")))
        self.wifi_on_minutes = max(0.0, float(wifi_cfg.get("on_minutes", 30)))
        self.wifi_status_seconds = float(wifi_cfg.get("status_seconds", 20))
        self.wifi_banner = bool(wifi_cfg.get("banner", True))
        if bool(wifi_cfg.get("gesture_enabled", True)):
            wifi_gesture = GestureConfig.from_dict(
                {**gesture_cfg, "corner": wifi_cfg.get("corner", "top_left")}
            )
            mode_gesture = self.gestures.get("mode")
            if mode_gesture is not None and mode_gesture.cfg.corner == wifi_gesture.corner:
                log.warning("wifi.corner matches gesture.corner; Wi‑Fi gesture disabled")
            else:
                self.gestures["wifi"] = CornerGesture(wifi_gesture, self.width, self.height)
        self.wifi_target = False
        self.wifi_off_at = 0.0
        self.wifi_screen_until = 0.0
        self.wifi_is_on: bool | None = None
        self.wifi_ip: str | None = None
        self._wifi_checked = -1e9
        self._wifi_was_busy = False

        tz_cfg = config.get("timezone") or {}
        self.tz = TimezoneControl()
        self.tz_status_seconds = float(tz_cfg.get("status_seconds", 4))
        self.tz_picker: TimezonePicker | None = None
        self.tz_target = "local"
        self.tz_screen_until = 0.0
        self.center_gesture: CenterLongPress | None = None
        if bool(tz_cfg.get("gesture_enabled", True)):
            self.center_gesture = CenterLongPress(
                self.width,
                self.height,
                size=int(tz_cfg.get("center_size", 140)),
                hold_seconds=float(tz_cfg.get("hold_seconds", 1.5)),
            )

        home_cfg = config.get("home_timezone") or {}
        self.home_enabled = bool(home_cfg.get("enabled", True))
        self.home_zone = load_home_zone(self.config_path, str(home_cfg.get("zone", "")))
        self.home_show_seconds = max(0.0, float(home_cfg.get("show_seconds", 12)))
        self.home_show_until = 0.0
        self.home_hint_until = 0.0
        self.home_gesture: CornerPress | None = None
        if self.home_enabled:
            corner = str(home_cfg.get("corner", "bottom_left"))
            mode_corner = (
                self.gestures["mode"].cfg.corner if "mode" in self.gestures else None
            )
            wifi_corner = (
                self.gestures["wifi"].cfg.corner if "wifi" in self.gestures else None
            )
            if corner in (mode_corner, wifi_corner):
                log.warning(
                    "home_timezone.corner %s conflicts with another gesture; home disabled",
                    corner,
                )
            else:
                self.home_gesture = CornerPress(
                    corner,
                    self.width,
                    self.height,
                    size=int(home_cfg.get("corner_size", 90)),
                    hold_seconds=float(home_cfg.get("hold_seconds", 1.5)),
                )

        self._was_night: bool | None = None
        self._peeking = False
        self._last_frame_key: tuple | None = None
        self.last_touch: tuple[float, float, str] | None = None
        self.fb_path: Path | None = None
        self.touch_reader: TouchReader | None = None
        self.screen: pygame.Surface | None = None

        self._init_display()
        # Draw upright into canvas; rotate onto the panel for stand orientation.
        self.canvas = pygame.Surface((self.width, self.height))
        self.clock = pygame.time.Clock()
        log.info("Logical %sx%s rotate=%s°", self.width, self.height, self.rotate)

        fonts = config["fonts"]
        date_font = fonts.get("date_font", "") or fonts.get("time_font", "")
        self.time_font = _load_font(fonts.get("time_font", ""), int(fonts["time_size"]))
        self.date_font = _load_font(date_font, int(fonts["date_size"]))
        self.ampm_font = _load_font(date_font, int(fonts["ampm_size"]))
        self.small_font = _load_font(date_font, 20)

    def _init_display(self) -> None:
        """Open kmsdrm window or software+fb1 path (LCD F on Lite)."""
        if self.driver in ("fb1", "framebuffer", "auto"):
            try:
                self.fb_path = find_panel_fb()
                os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
                os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
                pygame.init()
                pygame.display.set_mode((1, 1))
                touch = self.cfg["touch"]
                self.touch_reader = TouchReader(
                    self.fb_size[0],
                    self.fb_size[1],
                    swap_xy=bool(touch.get("swap_xy", False)),
                    invert_x=bool(touch.get("invert_x", False)),
                    invert_y=bool(touch.get("invert_y", False)),
                )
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
            self.screen = pygame.display.set_mode(self.fb_size, flags)
        except pygame.error as exc:
            raise RuntimeError(
                f"kmsdrm set_mode failed: {exc}. Try display.driver: fb1 in config.yaml"
            ) from exc
        pygame.mouse.set_visible(False)
        pygame.display.set_caption("Bedside Clock")
        self.driver = "kmsdrm"
        log.info("Display driver=kmsdrm %sx%s", *self.fb_size)

    # ---- state -----------------------------------------------------------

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

    # ---- touch -----------------------------------------------------------

    def _to_logical(self, x: float, y: float) -> tuple[float, float]:
        return map_touch(x, y, self.width, self.height, self.rotate)

    def _on_touch(self, kind: str, x: float, y: float, t: float) -> None:
        """Handle a touch in logical (as-seen) coordinates."""
        self.last_touch = (x, y, kind)
        if kind == "down":
            log.debug("touch down logical=(%.0f, %.0f)", x, y)
            if self.peek_seconds > 0 and self.mode == "clock":
                self.peek_until = t + self.peek_seconds
        if self.mode == "wifi" and kind == "down":
            self.mode = "clock"
            return
        if self.mode == "timezone":
            self._on_timezone_touch(kind, x, y, t)
            return
        if self.mode != "clock":
            return
        for name, gesture in self.gestures.items():
            if kind == "down":
                if gesture.on_down(x, y, t):
                    self._trigger(name, t)
            elif kind == "move":
                gesture.on_move(x, y, t)
            elif kind == "up":
                gesture.on_up(t)
        if self.center_gesture is not None:
            if kind == "down":
                self.center_gesture.on_down(x, y, t)
            elif kind == "move":
                self.center_gesture.on_move(x, y, t)
            elif kind == "up" and self.center_gesture.on_up(t):
                self._open_timezone_picker(t, target="local")
        if self.home_gesture is not None:
            if kind == "down":
                self.home_gesture.on_down(x, y, t)
            elif kind == "move":
                self.home_gesture.on_move(x, y, t)
            elif kind == "up":
                action = self.home_gesture.on_up(t)
                if action == "hold":
                    self._open_timezone_picker(t, target="home")
                elif action == "tap":
                    self._toggle_home_display(t)

    def _trigger(self, name: str, t: float) -> None:
        if name == "mode":
            log.info("Mode gesture recognised — opening-wallet countdown")
            self.mode = "test"
            self.test_until = t + self.test_screen_seconds
            self.handoff_error = ""
        elif name == "wifi":
            self._toggle_wifi(t)

    def _start_wallet_handoff(self, t: float) -> bool:
        """Launch wallet handoff. True means the run loop should exit."""
        if not self.handoff_enabled:
            log.info("Handoff disabled (gesture.handoff: false) — back to clock")
            self.mode = "clock"
            return False
        log.info("Starting wallet handoff")
        ok, err = switch_to_wallet()
        if ok:
            self.mode = "handoff"
            self._draw_handoff_wait()
            return True
        log.warning("Wallet handoff blocked: %s", err)
        self.handoff_error = err or "handoff failed"
        self.mode = "handoff_error"
        self.handoff_error_until = t + 12.0
        return False

    def _toggle_wifi(self, t: float) -> None:
        turn_on = not self.wifi.is_on()
        log.info("Wi‑Fi gesture recognised — turning Wi‑Fi %s", "on" if turn_on else "off")
        self.wifi_target = turn_on
        self.wifi.set_enabled(turn_on)
        self.wifi_off_at = t + self.wifi_on_minutes * 60 if turn_on and self.wifi_on_minutes else 0.0
        self.mode = "wifi"
        self.wifi_screen_until = t + self.wifi_status_seconds
        self._wifi_checked = -1e9

    def _toggle_home_display(self, t: float) -> None:
        if self.home_show_until and t < self.home_show_until:
            self.home_show_until = 0.0
            self.home_hint_until = 0.0
            self._last_frame_key = None
            return
        if not self.home_zone:
            log.info("Home timezone tap — not set yet")
            self.home_hint_until = t + max(3.0, self.home_show_seconds)
            self.home_show_until = 0.0
        else:
            log.info("Home timezone tap — showing %s", self.home_zone)
            self.home_show_until = t + self.home_show_seconds if self.home_show_seconds else t + 3600
            self.home_hint_until = 0.0
        self._last_frame_key = None

    def _open_timezone_picker(self, t: float, target: str = "local") -> None:
        self.tz_target = target
        label = "home" if target == "home" else "local"
        log.info("Timezone gesture recognised — opening %s Region / City picker", label)
        if target == "home":
            current = self.home_zone or self.tz.get()
        else:
            current = self.tz.get()
        zones = self.tz.list_zones()
        if not zones:
            self.tz_picker = TimezonePicker.from_zones(
                self.width, self.height, [], current, target=target
            )
            self.tz_picker.phase = "error"
            self.tz_picker.message = "No timezones found (install tzdata)"
            self.tz_screen_until = t + max(4.0, self.tz_status_seconds)
        else:
            self.tz_picker = TimezonePicker.from_zones(
                self.width, self.height, zones, current, target=target
            )
            self.tz_screen_until = 0.0
        self.mode = "timezone"
        self._last_frame_key = None

    def _on_timezone_touch(self, kind: str, x: float, y: float, t: float) -> None:
        picker = self.tz_picker
        if picker is None:
            self.mode = "clock"
            return
        if kind == "down":
            picker.on_down(x, y)
        elif kind == "move":
            picker.on_move(x, y)
        elif kind == "up":
            action = picker.on_up(x, y)
            if action in ("cancel", "dismiss"):
                self.mode = "clock"
                self.tz_picker = None
            elif action == "apply" and picker.selected_zone:
                zone = picker.selected_zone
                if picker.target == "home":
                    log.info("Setting home timezone to %s", zone)
                    try:
                        save_home_zone(self.config_path, zone)
                        self.home_zone = zone
                        picker.mark_done(zone)
                        self.tz_screen_until = t + self.tz_status_seconds
                    except OSError as exc:
                        picker.mark_error(str(exc))
                        self.tz_screen_until = t + max(4.0, self.tz_status_seconds)
                else:
                    log.info("Setting timezone to %s", zone)
                    self.tz.set_timezone(zone)
        self._last_frame_key = None

    def _poll_timezone_apply(self, t: float) -> None:
        picker = self.tz_picker
        if picker is None or picker.phase != "applying":
            return
        if picker.target == "home":
            return
        if self.tz.busy:
            return
        if self.tz.error:
            picker.mark_error(self.tz.error)
            self.tz_screen_until = t + max(4.0, self.tz_status_seconds)
        else:
            picker.mark_done(self.tz.last_set or picker.selected_zone or "")
            self.tz_screen_until = t + self.tz_status_seconds
        self._last_frame_key = None

    def _refresh_wifi(self, t: float) -> None:
        busy = self.wifi.busy
        if self._wifi_was_busy and not busy:
            self._wifi_checked = -1e9
        self._wifi_was_busy = busy
        interval = 1.0 if self.mode == "wifi" else 5.0
        if t - self._wifi_checked < interval:
            return
        self._wifi_checked = t
        self.wifi_is_on = self.wifi.is_on()
        self.wifi_ip = self.wifi.ip() if self.mode == "wifi" and self.wifi_is_on else None

    def _wifi_minutes_left(self, t: float) -> int:
        return max(0, math.ceil((self.wifi_off_at - t) / 60)) if self.wifi_off_at else 0

    def _handle_events(self) -> bool:
        """Return False to quit."""
        if self.touch_reader is not None:
            for ev in self.touch_reader.poll():
                lx, ly = self._to_logical(ev.x, ev.y)
                self._on_touch(ev.kind, lx, ly, ev.t)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_q):
                return False
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
                if event.type == pygame.MOUSEMOTION and not event.buttons[0]:
                    continue
                kind = {
                    pygame.MOUSEBUTTONDOWN: "down",
                    pygame.MOUSEBUTTONUP: "up",
                    pygame.MOUSEMOTION: "move",
                }[event.type]
                lx, ly = self._to_logical(float(event.pos[0]), float(event.pos[1]))
                self._on_touch(kind, lx, ly, time.monotonic())
        return True

    # ---- drawing ---------------------------------------------------------

    def _present(self) -> None:
        frame = self.canvas
        if self.rotate:
            # pygame rotates counter-clockwise; 90/270 turn landscape UI into 320×480 fb
            frame = pygame.transform.rotate(self.canvas, self.rotate)
        if self.fb_path is not None:
            blit_to_fb(frame, self.fb_path)
        elif self.screen is not None:
            self.screen.blit(frame, (0, 0))
            pygame.display.flip()

    def _draw_clock(self, now: datetime, t: float) -> None:
        night = self._night_active(now)
        peeking = self._peeking_now()
        if night != self._was_night or peeking != self._peeking:
            self._apply_backlight(night, peeking)
            self._was_night = night
            self._peeking = peeking

        colors = self._palette(night, peeking)
        self.canvas.fill(colors["background"])

        banner_h = 0
        if self.wifi_banner and self.wifi_is_on:
            banner_h = self._draw_radios_banner()

        time_str, ampm = self._format_time(now)
        date_fmt = self.cfg["time_format"].get("date", "%A, %B %-d")
        date_str = _strftime_safe(now, date_fmt)

        time_surf = self.time_font.render(time_str, True, colors["time"])
        date_surf = self.date_font.render(date_str, True, colors["date"])

        cx = self.width // 2
        time_rect = time_surf.get_rect(center=(cx, int(self.height * 0.42)))
        self.canvas.blit(time_surf, time_rect)

        if ampm:
            ampm_surf = self.ampm_font.render(ampm, True, colors["accent"])
            ampm_rect = ampm_surf.get_rect(
                midleft=(time_rect.right + 8, time_rect.centery + 14)
            )
            if ampm_rect.right > self.width - 6:
                ampm_rect = ampm_surf.get_rect(midtop=(cx, time_rect.bottom + 4))
            self.canvas.blit(ampm_surf, ampm_rect)

        self._draw_home_line(colors, banner_h, time_rect.top, t)

        date_rect = date_surf.get_rect(center=(cx, int(self.height * 0.68)))
        self.canvas.blit(date_surf, date_rect)

        line_y = date_rect.bottom + 10
        line_w = min(self.width // 3, date_rect.width)
        pygame.draw.line(
            self.canvas,
            colors["accent"],
            (cx - line_w // 2, line_y),
            (cx + line_w // 2, line_y),
            2,
        )

        for gesture in self.gestures.values():
            self._draw_gesture_feedback(gesture, colors["accent"], t)
        if self.center_gesture is not None:
            self._draw_center_feedback(self.center_gesture, colors["accent"], t)
        if self.home_gesture is not None:
            self._draw_center_feedback(self.home_gesture, colors["accent"], t)
        self._present()

    def _draw_radios_banner(self) -> int:
        """Full-width red strip so it's obvious the radio is still up. Returns height."""
        height = max(28, self.small_font.get_height() + 10)
        pygame.draw.rect(self.canvas, (196, 30, 30), (0, 0, self.width, height))
        label = self.small_font.render("Radios On", True, (255, 255, 255))
        self.canvas.blit(label, label.get_rect(center=(self.width // 2, height // 2)))
        return height

    def _draw_home_line(
        self,
        colors: dict[str, tuple[int, int, int]],
        banner_h: int,
        time_top: int,
        t: float,
    ) -> None:
        """Home time sits above the main clock and below the Radios On banner."""
        showing = self.home_show_until and t < self.home_show_until
        hinting = self.home_hint_until and t < self.home_hint_until
        if not showing and not hinting:
            return
        if hinting and not showing:
            text = "Long-press corner to set home"
            color = colors["date"]
        else:
            home_dt = home_now(self.home_zone)
            if home_dt is None:
                text = "Home timezone unavailable"
                color = colors["date"]
            else:
                time_str, ampm = self._format_time(home_dt)
                city = home_label(self.home_zone)
                stamp = f"{time_str} {ampm}".strip()
                text = f"Home · {city} · {stamp}"
                color = colors["accent"]
        surf = self.small_font.render(text[:48], True, color)
        # Prefer just under the banner; keep clear of the main time digits.
        y = banner_h + 10
        max_bottom = time_top - 6
        rect = surf.get_rect(midtop=(self.width // 2, y))
        if rect.bottom > max_bottom:
            rect.bottom = max_bottom
        if rect.top < banner_h + 2:
            rect.top = banner_h + 2
        self.canvas.blit(surf, rect)

    def _draw_gesture_feedback(
        self, g: CornerGesture, color: tuple[int, int, int], t: float
    ) -> None:
        if g.state == g.IDLE:
            return
        x0, y0, x1, y1 = g.rect
        center = ((x0 + x1) // 2, (y0 + y1) // 2)
        radius = max(12, (x1 - x0) // 4)
        box = pygame.Rect(center[0] - radius, center[1] - radius, radius * 2, radius * 2)
        progress = g.progress(t)
        if progress >= 1.0:
            pygame.draw.circle(self.canvas, color, center, radius, 3)
        elif progress > 0:
            start = math.pi / 2
            pygame.draw.arc(self.canvas, color, box, start, start + progress * 2 * math.pi, 3)
        if g.state == g.ARMED:
            for i in range(g.cfg.taps):
                dot = (center[0] - 14 + i * 14, center[1])
                pygame.draw.circle(self.canvas, color, dot, 4, 0 if i < g.taps else 1)

    def _draw_center_feedback(
        self, g: CenterLongPress, color: tuple[int, int, int], t: float
    ) -> None:
        if g.state == g.IDLE:
            return
        x0, y0, x1, y1 = g.rect
        center = ((x0 + x1) // 2, (y0 + y1) // 2)
        radius = max(16, (x1 - x0) // 5)
        box = pygame.Rect(center[0] - radius, center[1] - radius, radius * 2, radius * 2)
        progress = g.progress(t)
        if progress >= 1.0:
            pygame.draw.circle(self.canvas, color, center, radius, 3)
        elif progress > 0:
            start = math.pi / 2
            pygame.draw.arc(self.canvas, color, box, start, start + progress * 2 * math.pi, 3)

    def _draw_timezone(self, t: float) -> None:
        picker = self.tz_picker
        if picker is None:
            return
        self.canvas.fill((12, 18, 28))
        cx = self.width // 2
        title = self.date_font.render(picker.title(), True, (230, 238, 245))
        self.canvas.blit(title, title.get_rect(midtop=(cx, 8)))

        if picker.phase in ("done", "error", "applying"):
            color = (230, 170, 170) if picker.phase == "error" else (160, 200, 220)
            msg = picker.message
            if picker.phase == "done":
                msg = display_zone(picker.message)
            elif picker.phase == "applying":
                msg = display_zone(picker.message) if "/" in picker.message else picker.message
            body = self.small_font.render(msg[:42], True, color)
            self.canvas.blit(body, body.get_rect(center=(cx, int(self.height * 0.48))))
            if picker.phase != "applying":
                remaining = max(0, math.ceil(self.tz_screen_until - t)) if self.tz_screen_until else 0
                foot = self.small_font.render(
                    f"Tap to close · {remaining}", True, (100, 120, 140)
                )
                self.canvas.blit(foot, foot.get_rect(center=(cx, int(self.height * 0.82))))
            self._present()
            return

        cur = self.small_font.render(
            f"Now: {display_zone(picker.current)}"[:48], True, (120, 150, 170)
        )
        self.canvas.blit(cur, cur.get_rect(midtop=(cx, 36)))

        # Clip list area
        list_rect = pygame.Rect(0, picker.list_top, self.width, picker.list_height)
        prev_clip = self.canvas.get_clip()
        self.canvas.set_clip(list_rect)
        for i, item in enumerate(picker.items):
            y = picker.list_top + int(i * picker.row_height - picker.scroll)
            if y + picker.row_height < picker.list_top or y > picker.list_bottom:
                continue
            label = picker.label_for(item)
            selected = (
                (picker.phase == "region" and item == split_zone(picker.current)[0])
                or (picker.phase == "city" and item == picker.current)
            )
            color = (210, 230, 245) if selected else (170, 190, 210)
            surf = self.small_font.render(label[:36], True, color)
            self.canvas.blit(
                surf, surf.get_rect(midleft=(24, y + picker.row_height // 2))
            )
            if selected:
                pygame.draw.circle(
                    self.canvas,
                    (90, 160, 200),
                    (self.width - 28, y + picker.row_height // 2),
                    5,
                )
        self.canvas.set_clip(prev_clip)

        pygame.draw.line(
            self.canvas,
            (40, 55, 70),
            (0, picker.list_bottom),
            (self.width, picker.list_bottom),
            1,
        )
        foot = self.small_font.render(
            f"{picker.footer_left()}  ·  scroll / tap", True, (120, 140, 160)
        )
        self.canvas.blit(
            foot, foot.get_rect(center=(cx, (picker.list_bottom + self.height) // 2))
        )
        self._present()

    def _draw_test(self, t: float) -> None:
        remaining = max(0, math.ceil(self.test_until - t))
        idle = self.wallet_idle_minutes
        idle_label = "1-minute" if idle == 1 else f"{idle}-minute"
        self.canvas.fill((10, 32, 40))
        cx = self.width // 2
        title = self.date_font.render("Opening wallet", True, (230, 240, 245))
        line1 = self.small_font.render(
            "Bedside clock will resume", True, (150, 190, 200)
        )
        line2 = self.small_font.render(
            f"after a {idle_label} idle timeout.", True, (150, 190, 200)
        )
        foot = self.small_font.render("Starting in", True, (150, 190, 200))
        count = self.time_font.render(str(remaining), True, (120, 200, 220))
        self.canvas.blit(title, title.get_rect(center=(cx, int(self.height * 0.14))))
        self.canvas.blit(line1, line1.get_rect(center=(cx, int(self.height * 0.30))))
        self.canvas.blit(line2, line2.get_rect(center=(cx, int(self.height * 0.40))))
        self.canvas.blit(foot, foot.get_rect(center=(cx, int(self.height * 0.56))))
        self.canvas.blit(count, count.get_rect(center=(cx, int(self.height * 0.78))))
        self._present()

    def _draw_handoff_wait(self) -> None:
        self.canvas.fill((10, 32, 40))
        cx = self.width // 2
        title = self.date_font.render("Starting wallet…", True, (230, 240, 245))
        body = self.small_font.render("Radios off · panel handoff", True, (150, 190, 200))
        self.canvas.blit(title, title.get_rect(center=(cx, int(self.height * 0.40))))
        self.canvas.blit(body, body.get_rect(center=(cx, int(self.height * 0.58))))
        self._present()

    def _draw_handoff_error(self, t: float) -> None:
        remaining = max(0, math.ceil(self.handoff_error_until - t))
        self.canvas.fill((48, 12, 12))
        cx = self.width // 2
        title = self.date_font.render("Wallet handoff failed", True, (255, 220, 220))
        err = (self.handoff_error or "unknown error")[:48]
        body = self.small_font.render(err, True, (230, 170, 170))
        foot = self.small_font.render(
            f"Back to clock · {remaining}", True, (200, 140, 140)
        )
        self.canvas.blit(title, title.get_rect(center=(cx, int(self.height * 0.28))))
        self.canvas.blit(body, body.get_rect(center=(cx, int(self.height * 0.48))))
        self.canvas.blit(foot, foot.get_rect(center=(cx, int(self.height * 0.72))))
        self._present()

    def _wifi_lines(self, t: float) -> tuple[str, list[str]]:
        verb = "on" if self.wifi_target else "off"
        if self.wifi.busy:
            return f"Turning Wi‑Fi {verb}…", []
        if self.wifi.error:
            return "Wi‑Fi switch failed", [self.wifi.error[:44], "Run install.sh again"]
        if not self.wifi_is_on:
            if self.wifi_target:
                return "Wi‑Fi still off", ["Radio is blocked (check config.txt)"]
            return "Wi‑Fi off", ["Repeat the gesture to turn it on"]
        host = socket.gethostname()
        lines = [f"{host}.local  {self.wifi_ip}" if self.wifi_ip else "Connecting…"]
        if self.wifi_off_at:
            lines.append(f"Turns off in {self._wifi_minutes_left(t)} min")
        else:
            lines.append("Repeat the gesture to turn it off")
        return "Wi‑Fi on", lines

    def _draw_wifi(self, t: float) -> None:
        remaining = max(0, math.ceil(self.wifi_screen_until - t))
        title, lines = self._wifi_lines(t)
        self.canvas.fill((14, 22, 34))
        cx = self.width // 2
        title_surf = self.date_font.render(title, True, (230, 238, 245))
        self.canvas.blit(title_surf, title_surf.get_rect(center=(cx, int(self.height * 0.24))))
        for i, line in enumerate(lines):
            surf = self.small_font.render(line, True, (160, 190, 215))
            self.canvas.blit(surf, surf.get_rect(center=(cx, int(self.height * (0.46 + i * 0.13)))))
        foot = self.small_font.render(f"Tap to close · {remaining}", True, (100, 120, 140))
        self.canvas.blit(foot, foot.get_rect(center=(cx, int(self.height * 0.88))))
        self._present()

    def _draw_touch_test(self) -> None:
        self.canvas.fill((12, 12, 16))
        for gesture in self.gestures.values():
            x0, y0, x1, y1 = gesture.rect
            pygame.draw.rect(self.canvas, (90, 140, 180), (x0, y0, x1 - x0, y1 - y0), 2)
        if self.center_gesture is not None:
            x0, y0, x1, y1 = self.center_gesture.rect
            pygame.draw.rect(self.canvas, (180, 140, 90), (x0, y0, x1 - x0, y1 - y0), 2)
        if self.home_gesture is not None:
            x0, y0, x1, y1 = self.home_gesture.rect
            pygame.draw.rect(self.canvas, (140, 180, 120), (x0, y0, x1 - x0, y1 - y0), 2)
        hint = self.small_font.render(
            "BR wallet · TL Wi‑Fi · BL home · Center TZ", True, (180, 190, 200)
        )
        self.canvas.blit(hint, hint.get_rect(center=(self.width // 2, 24)))
        if self.last_touch is not None:
            x, y, kind = self.last_touch
            color = (240, 120, 80) if kind != "up" else (120, 120, 130)
            pygame.draw.line(self.canvas, color, (x - 16, y), (x + 16, y), 2)
            pygame.draw.line(self.canvas, color, (x, y - 16), (x, y + 16), 2)
            label = self.small_font.render(f"{kind} ({x:.0f}, {y:.0f})", True, (220, 220, 230))
            self.canvas.blit(label, label.get_rect(center=(self.width // 2, self.height // 2)))
        self._present()

    # ---- main loops ------------------------------------------------------

    def _frame_key(self, now: datetime, t: float) -> tuple:
        if self.mode == "test":
            return ("test", math.ceil(self.test_until - t))
        if self.mode == "handoff":
            return ("handoff",)
        if self.mode == "handoff_error":
            return ("handoff_error", math.ceil(self.handoff_error_until - t), self.handoff_error)
        if self.mode == "wifi":
            return (
                "wifi",
                math.ceil(self.wifi_screen_until - t),
                self._wifi_lines(t),
            )
        if self.mode == "timezone":
            picker = self.tz_picker
            if picker is None:
                return ("timezone", None)
            return (
                "timezone",
                picker.target,
                picker.phase,
                picker.region,
                round(picker.scroll),
                picker.message,
                math.ceil(self.tz_screen_until - t) if self.tz_screen_until else 0,
                self.tz.busy,
            )
        gestures = tuple(
            (g.state, round(g.progress(t) * 10), g.taps) for g in self.gestures.values()
        )
        center = (
            (self.center_gesture.state, round(self.center_gesture.progress(t) * 10))
            if self.center_gesture is not None
            else None
        )
        home = (
            (self.home_gesture.state, round(self.home_gesture.progress(t) * 10))
            if self.home_gesture is not None
            else None
        )
        home_line = (
            math.ceil(self.home_show_until - t) if self.home_show_until else 0,
            math.ceil(self.home_hint_until - t) if self.home_hint_until else 0,
            self.home_zone,
        )
        wifi = (self.wifi_is_on, self._wifi_minutes_left(t))
        return ("clock", now.second, self._peeking_now(), gestures, center, home, home_line, wifi)

    def run(self) -> int:
        self._apply_backlight(False, False)
        running = True
        try:
            while running:
                running = self._handle_events()
                t = time.monotonic()
                now = datetime.now()
                for gesture in self.gestures.values():
                    gesture.tick(t)
                if self.center_gesture is not None:
                    self.center_gesture.tick(t)
                if self.home_gesture is not None:
                    self.home_gesture.tick(t)
                if self.home_show_until and t >= self.home_show_until:
                    self.home_show_until = 0.0
                if self.home_hint_until and t >= self.home_hint_until:
                    self.home_hint_until = 0.0
                if self.mode == "test" and t >= self.test_until:
                    if self._start_wallet_handoff(t):
                        return 0
                if self.mode == "handoff_error" and t >= self.handoff_error_until:
                    self.mode = "clock"
                    self.handoff_error = ""
                if self.mode == "wifi" and t >= self.wifi_screen_until:
                    self.mode = "clock"
                if self.mode == "timezone":
                    self._poll_timezone_apply(t)
                    if (
                        self.tz_screen_until
                        and t >= self.tz_screen_until
                        and self.tz_picker is not None
                        and self.tz_picker.phase in ("done", "error")
                    ):
                        self.mode = "clock"
                        self.tz_picker = None
                        self.tz_screen_until = 0.0
                if self.wifi_off_at and t >= self.wifi_off_at:
                    log.info("Wi‑Fi on-time elapsed — turning Wi‑Fi off")
                    self.wifi_off_at = 0.0
                    self.wifi_target = False
                    self.wifi.set_enabled(False)
                self._refresh_wifi(t)
                key = self._frame_key(now, t)
                if key != self._last_frame_key:
                    if self.mode == "test":
                        self._draw_test(t)
                    elif self.mode == "handoff":
                        self._draw_handoff_wait()
                    elif self.mode == "handoff_error":
                        self._draw_handoff_error(t)
                    elif self.mode == "wifi":
                        self._draw_wifi(t)
                    elif self.mode == "timezone":
                        self._draw_timezone(t)
                    else:
                        self._draw_clock(now, t)
                    self._last_frame_key = key
                self.clock.tick(POLL_HZ)
        finally:
            if self.touch_reader is not None:
                self.touch_reader.close()
            pygame.quit()
        return 0

    def run_touch_test(self) -> int:
        """Draw a crosshair where each touch lands, in the rotated layout."""
        self.backlight.set_level(100)
        self.last_touch = None
        self._draw_touch_test()
        running = True
        try:
            while running:
                before = self.last_touch
                running = self._handle_events()
                if self.last_touch != before:
                    self._draw_touch_test()
                self.clock.tick(POLL_HZ)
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
        "--touch-test",
        action="store_true",
        help="Show a crosshair where touches land (check rotation / touch alignment)",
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

    app = BedsideClock(config, config_path=config_path)
    if args.touch_test:
        return app.run_touch_test()
    return app.run()


if __name__ == "__main__":
    sys.exit(main())
