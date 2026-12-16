"""Watch the touchscreen while the wallet is open; hand back on idle.

Any evdev activity on the Goodix/touch device resets the idle deadline.
After ``--seconds`` with no activity, starts ``bedside-mode clock`` via a
separate systemd unit (so this watcher is not killed mid-handback).
"""

from __future__ import annotations

import argparse
import logging
import os
import select
import struct
import subprocess
import sys
import time

from bedside_clock.touch_linux import EVENT_FORMAT, EVENT_SIZE, find_touch_device

log = logging.getLogger(__name__)

EV_KEY = 0x01
EV_ABS = 0x03
HELPER = "/usr/local/sbin/bedside-mode"
HANDBACK_UNIT = "bedside-handback"


def open_touch_fd() -> tuple[int, str]:
    path = find_touch_device()
    if path is None:
        raise RuntimeError("no touch input device found")
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    return fd, str(path)


def drain_activity(fd: int) -> bool:
    """Return True if any key/abs touch activity was pending."""
    saw = False
    while True:
        ready, _, _ = select.select([fd], [], [], 0)
        if not ready:
            break
        try:
            raw = os.read(fd, EVENT_SIZE * 64)
        except BlockingIOError:
            break
        except OSError as exc:
            log.warning("touch read failed: %s", exc)
            break
        for offset in range(0, len(raw) - EVENT_SIZE + 1, EVENT_SIZE):
            _sec, _usec, etype, _code, _value = struct.unpack_from(
                EVENT_FORMAT, raw, offset
            )
            if etype in (EV_KEY, EV_ABS):
                saw = True
    return saw


def trigger_handback() -> None:
    """Run handback as a separate unit so stopping the watcher cannot abort it."""
    log.info("Idle timeout — requesting bedside-mode clock")
    result = subprocess.run(
        [
            "systemd-run",
            f"--unit={HANDBACK_UNIT}",
            HELPER,
            "clock",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        msg = (result.stderr or result.stdout or "").strip()
        log.error("handback failed: %s", msg or f"exit {result.returncode}")
        # Fallback: try direct call (works when not under a unit we will stop).
        subprocess.Popen(
            [HELPER, "clock"],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def run(idle_seconds: float) -> int:
    idle_seconds = max(15.0, float(idle_seconds))
    fd, path = open_touch_fd()
    log.info("Watching %s — handback after %.0fs idle", path, idle_seconds)
    last = time.monotonic()
    try:
        while True:
            ready, _, _ = select.select([fd], [], [], 1.0)
            now = time.monotonic()
            if ready and drain_activity(fd):
                last = now
                log.debug("touch activity — idle reset")
            if now - last >= idle_seconds:
                trigger_handback()
                return 0
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Touch idle handback for wallet mode")
    parser.add_argument(
        "--seconds",
        type=float,
        required=True,
        help="Seconds without touch before returning to the clock",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return run(args.seconds)
    except Exception as exc:
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
