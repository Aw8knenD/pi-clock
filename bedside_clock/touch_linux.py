"""Minimal Linux input reader for capacitive tap detection."""

from __future__ import annotations

import logging
import select
import struct
from pathlib import Path

log = logging.getLogger(__name__)

EV_KEY = 0x01
EV_ABS = 0x03
BTN_TOUCH = 0x14A
ABS_MT_POSITION_X = 0x35
ABS_MT_POSITION_Y = 0x36
EVENT_FORMAT = "llHHi"
EVENT_SIZE = struct.calcsize(EVENT_FORMAT)


def find_touch_device() -> Path | None:
    devices = Path("/proc/bus/input/devices")
    if not devices.exists():
        return None
    text = devices.read_text(encoding="utf-8", errors="ignore")
    blocks = text.split("\n\n")
    for block in blocks:
        lower = block.lower()
        if "goodix" not in lower and "touch" not in lower:
            continue
        for line in block.splitlines():
            if line.startswith("H:") and "event" in line:
                for part in line.split():
                    if part.startswith("event"):
                        path = Path("/dev/input") / part
                        if path.exists():
                            return path
    # Fallback: first event node
    for path in sorted(Path("/dev/input").glob("event*")):
        return path
    return None


class TouchTapReader:
    """Detect touch press events; returns True from poll() on new taps."""

    def __init__(self) -> None:
        self.path = find_touch_device()
        self._fd: int | None = None
        if self.path is None:
            log.warning("No touch input device found")
            return
        try:
            self._fd = os_open(self.path)
            log.info("Touch device: %s", self.path)
        except OSError as exc:
            log.warning("Cannot open touch device %s: %s", self.path, exc)
            self._fd = None

    def poll(self) -> bool:
        if self._fd is None:
            return False
        tapped = False
        while True:
            ready, _, _ = select.select([self._fd], [], [], 0)
            if not ready:
                break
            data = os_read(self._fd, EVENT_SIZE)
            if len(data) < EVENT_SIZE:
                break
            _sec, _usec, etype, code, value = struct.unpack(EVENT_FORMAT, data)
            if etype == EV_KEY and code == BTN_TOUCH and value == 1:
                tapped = True
            elif etype == EV_ABS and code in (ABS_MT_POSITION_X, ABS_MT_POSITION_Y):
                # Position stream without BTN_TOUCH still counts as activity
                tapped = True
        return tapped

    def close(self) -> None:
        if self._fd is not None:
            os_close(self._fd)
            self._fd = None


def os_open(path: Path) -> int:
    import os

    return os.open(path, os.O_RDONLY | os.O_NONBLOCK)


def os_read(fd: int, size: int) -> bytes:
    import os

    try:
        return os.read(fd, size)
    except BlockingIOError:
        return b""


def os_close(fd: int) -> None:
    import os

    os.close(fd)
