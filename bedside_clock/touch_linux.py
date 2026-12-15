"""Linux evdev reader for the Goodix touch panel (no python-evdev dependency)."""

from __future__ import annotations

import fcntl
import logging
import os
import select
import struct
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03
SYN_REPORT = 0
BTN_TOUCH = 0x14A
ABS_X = 0x00
ABS_Y = 0x01
ABS_MT_SLOT = 0x2F
ABS_MT_POSITION_X = 0x35
ABS_MT_POSITION_Y = 0x36
ABS_MT_TRACKING_ID = 0x39
EVENT_FORMAT = "llHHi"
EVENT_SIZE = struct.calcsize(EVENT_FORMAT)


@dataclass(frozen=True)
class TouchEvent:
    kind: str  # "down" | "move" | "up"
    x: float  # physical framebuffer pixels
    y: float
    t: float  # time.monotonic()


def _eviocgabs(code: int) -> int:
    # _IOR('E', 0x40 + code, struct input_absinfo) — six int32s
    return (2 << 30) | (24 << 16) | (ord("E") << 8) | (0x40 + code)


def read_abs_range(fd: int, code: int) -> tuple[int, int] | None:
    buf = bytearray(24)
    try:
        fcntl.ioctl(fd, _eviocgabs(code), buf)
    except OSError:
        return None
    _value, lo, hi, _fuzz, _flat, _res = struct.unpack("6i", buf)
    if hi <= lo:
        return None
    return lo, hi


def scale_touch(
    raw_x: int,
    raw_y: int,
    x_range: tuple[int, int],
    y_range: tuple[int, int],
    fb_width: int,
    fb_height: int,
    *,
    swap_xy: bool = False,
    invert_x: bool = False,
    invert_y: bool = False,
) -> tuple[float, float]:
    """Map raw touch axes onto the physical framebuffer."""
    nx = (raw_x - x_range[0]) / (x_range[1] - x_range[0])
    ny = (raw_y - y_range[0]) / (y_range[1] - y_range[0])
    if swap_xy:
        nx, ny = ny, nx
    if invert_x:
        nx = 1.0 - nx
    if invert_y:
        ny = 1.0 - ny
    nx = min(1.0, max(0.0, nx))
    ny = min(1.0, max(0.0, ny))
    return nx * (fb_width - 1), ny * (fb_height - 1)


def find_touch_device() -> Path | None:
    devices = Path("/proc/bus/input/devices")
    if not devices.exists():
        return None
    text = devices.read_text(encoding="utf-8", errors="ignore")
    for block in text.split("\n\n"):
        lower = block.lower()
        if "goodix" not in lower and "touch" not in lower:
            continue
        for line in block.splitlines():
            if not line.startswith("H:"):
                continue
            for part in line.split():
                if part.startswith("event"):
                    path = Path("/dev/input") / part
                    if path.exists():
                        return path
    return None


class TouchReader:
    """Emit down/move/up events in physical framebuffer coordinates."""

    def __init__(
        self,
        fb_width: int,
        fb_height: int,
        *,
        swap_xy: bool = False,
        invert_x: bool = False,
        invert_y: bool = False,
    ) -> None:
        self.fb_width = fb_width
        self.fb_height = fb_height
        self.swap_xy = swap_xy
        self.invert_x = invert_x
        self.invert_y = invert_y
        self._fd: int | None = None
        self._raw_x = 0
        self._raw_y = 0
        self._pressed = False
        self._reported_pressed = False
        self._pos_changed = False
        self._slot = 0
        self._saw_abs_x = False

        self.path = find_touch_device()
        if self.path is None:
            log.warning("No touch input device found")
            return
        try:
            self._fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError as exc:
            log.warning("Cannot open touch device %s: %s", self.path, exc)
            return

        fallback = (0, max(fb_width, fb_height))
        self.x_range = (
            read_abs_range(self._fd, ABS_X)
            or read_abs_range(self._fd, ABS_MT_POSITION_X)
            or fallback
        )
        self.y_range = (
            read_abs_range(self._fd, ABS_Y)
            or read_abs_range(self._fd, ABS_MT_POSITION_Y)
            or fallback
        )
        log.info(
            "Touch device %s x=%s y=%s swap=%s invert_x=%s invert_y=%s",
            self.path,
            self.x_range,
            self.y_range,
            swap_xy,
            invert_x,
            invert_y,
        )

    def _position(self) -> tuple[float, float]:
        return scale_touch(
            self._raw_x,
            self._raw_y,
            self.x_range,
            self.y_range,
            self.fb_width,
            self.fb_height,
            swap_xy=self.swap_xy,
            invert_x=self.invert_x,
            invert_y=self.invert_y,
        )

    def poll(self) -> list[TouchEvent]:
        if self._fd is None:
            return []
        events: list[TouchEvent] = []
        while True:
            ready, _, _ = select.select([self._fd], [], [], 0)
            if not ready:
                break
            try:
                data = os.read(self._fd, EVENT_SIZE * 64)
            except BlockingIOError:
                break
            if not data:
                break
            for offset in range(0, len(data) - EVENT_SIZE + 1, EVENT_SIZE):
                _s, _us, etype, code, value = struct.unpack_from(EVENT_FORMAT, data, offset)
                self._handle(etype, code, value, events)
        return events

    def _handle(self, etype: int, code: int, value: int, events: list[TouchEvent]) -> None:
        if etype == EV_KEY and code == BTN_TOUCH:
            self._pressed = bool(value)
        elif etype == EV_ABS:
            if code == ABS_X:
                self._saw_abs_x = True
                self._raw_x = value
                self._pos_changed = True
            elif code == ABS_Y:
                self._raw_y = value
                self._pos_changed = True
            elif code == ABS_MT_SLOT:
                self._slot = value
            elif self._slot == 0 and not self._saw_abs_x:
                if code == ABS_MT_POSITION_X:
                    self._raw_x = value
                    self._pos_changed = True
                elif code == ABS_MT_POSITION_Y:
                    self._raw_y = value
                    self._pos_changed = True
                elif code == ABS_MT_TRACKING_ID:
                    self._pressed = value >= 0
        elif etype == EV_SYN and code == SYN_REPORT:
            now = time.monotonic()
            x, y = self._position()
            if self._pressed and not self._reported_pressed:
                events.append(TouchEvent("down", x, y, now))
            elif not self._pressed and self._reported_pressed:
                events.append(TouchEvent("up", x, y, now))
            elif self._pressed and self._pos_changed:
                events.append(TouchEvent("move", x, y, now))
            self._reported_pressed = self._pressed
            self._pos_changed = False

    def close(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
