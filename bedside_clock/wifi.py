"""Wi‑Fi radio control for the hidden top-left gesture.

Reading state needs no privileges (rfkill sysfs, `ip`). Switching runs a
root-owned helper through a narrow sudoers rule installed by install.sh.
"""

from __future__ import annotations

import logging
import subprocess
import threading
from pathlib import Path

log = logging.getLogger(__name__)

HELPER = "/usr/local/sbin/bedside-wifi"
RFKILL_ROOT = Path("/sys/class/rfkill")


def wifi_radio_on(rfkill_root: Path = RFKILL_ROOT) -> bool | None:
    """True if any wlan radio is unblocked, False if all blocked, None if no radio."""
    found = False
    for dev in sorted(rfkill_root.glob("rfkill*")):
        try:
            if (dev / "type").read_text().strip() != "wlan":
                continue
            found = True
            soft = (dev / "soft").read_text().strip()
            hard = (dev / "hard").read_text().strip()
        except OSError:
            continue
        if soft == "0" and hard == "0":
            return True
    return False if found else None


def wifi_ipv4(interface: str) -> str | None:
    try:
        out = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", "dev", interface],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        parts = line.split()
        if "inet" in parts:
            return parts[parts.index("inet") + 1].split("/")[0]
    return None


class WifiControl:
    def __init__(self, interface: str = "wlan0", helper: str = HELPER) -> None:
        self.interface = interface
        self.helper = helper
        self.busy = False
        self.error = ""
        self._lock = threading.Lock()

    def is_on(self) -> bool | None:
        return wifi_radio_on()

    def ip(self) -> str | None:
        return wifi_ipv4(self.interface)

    def set_enabled(self, on: bool) -> None:
        """Switch the radio in the background so the UI keeps drawing."""
        with self._lock:
            if self.busy:
                return
            self.busy = True
            self.error = ""
        threading.Thread(target=self._run, args=(on,), daemon=True).start()

    def _run(self, on: bool) -> None:
        action = "on" if on else "off"
        try:
            result = subprocess.run(
                ["sudo", "-n", self.helper, action],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if result.returncode != 0:
                msg = (result.stderr or result.stdout).strip().splitlines()
                self.error = msg[-1] if msg else f"exit {result.returncode}"
                log.warning("Wi‑Fi %s failed: %s", action, self.error)
            else:
                log.info("Wi‑Fi %s", action)
        except (OSError, subprocess.SubprocessError) as exc:
            self.error = str(exc)
            log.warning("Wi‑Fi %s failed: %s", action, exc)
        finally:
            self.busy = False
