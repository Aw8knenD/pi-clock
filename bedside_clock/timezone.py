"""Timezone listing and change helper for the center long-press picker."""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

HELPER = "/usr/local/sbin/bedside-timezone"
ZONEINFO = Path("/usr/share/zoneinfo")
SKIP_TOP = frozenset(
    {
        "posix",
        "right",
        "SystemV",
        "localtime",
        "tzdata.zi",
        "leapseconds",
        "leap-seconds.list",
        "iso3166.tab",
        "zone.tab",
        "zone1970.tab",
        "zonenow.tab",
    }
)


def split_zone(name: str) -> tuple[str, str]:
    """Return (region, city) for ``Area/Location`` (city may contain ``/``)."""
    if "/" not in name:
        return "Other", name
    region, city = name.split("/", 1)
    return region, city


def display_city(city: str) -> str:
    return city.replace("_", " ").replace("/", " / ")


def display_zone(name: str) -> str:
    region, city = split_zone(name)
    return f"{region} / {display_city(city)}"


def list_zones_from_tree(root: Path = ZONEINFO) -> list[str]:
    """IANA zone names under ``root`` (Area/Location…), no posix/right trees."""
    if not root.is_dir():
        return []
    zones: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            continue
        parts = rel.split("/")
        if parts[0] in SKIP_TOP:
            continue
        if len(parts) < 2:
            continue
        if any(part.startswith("+") for part in parts):
            continue
        zones.append(rel)
    return sorted(set(zones))


def regions_and_cities(zones: list[str]) -> dict[str, list[str]]:
    """Map region → sorted list of full zone names in that region."""
    out: dict[str, list[str]] = {}
    for name in zones:
        region, _ = split_zone(name)
        out.setdefault(region, []).append(name)
    for region in out:
        out[region].sort()
    return dict(sorted(out.items()))


def read_timezone_file() -> str | None:
    localtime = Path("/etc/localtime")
    try:
        if localtime.is_symlink():
            target = os.readlink(localtime)
            marker = "zoneinfo/"
            if marker in target:
                return target.split(marker, 1)[1]
    except OSError:
        return None
    return None


def refresh_process_timezone() -> None:
    """Pick up a new system zone inside this long-running process."""
    os.environ.pop("TZ", None)
    time.tzset()


class TimezoneControl:
    def __init__(self, helper: str = HELPER) -> None:
        self.helper = helper
        self.busy = False
        self.error = ""
        self.last_set = ""
        self._lock = threading.Lock()

    def get(self) -> str:
        try:
            result = subprocess.run(
                ["sudo", "-n", self.helper, "get"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if result.returncode == 0:
                value = (result.stdout or "").strip().splitlines()
                if value:
                    return value[-1]
        except (OSError, subprocess.SubprocessError) as exc:
            log.debug("timezone get via helper failed: %s", exc)
        fallback = read_timezone_file()
        return fallback or "UTC"

    def list_zones(self) -> list[str]:
        try:
            result = subprocess.run(
                ["sudo", "-n", self.helper, "list"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if result.returncode == 0 and result.stdout.strip():
                return [line.strip() for line in result.stdout.splitlines() if "/" in line]
        except (OSError, subprocess.SubprocessError) as exc:
            log.debug("timezone list via helper failed: %s", exc)
        return list_zones_from_tree()

    def set_timezone(self, zone: str) -> None:
        with self._lock:
            if self.busy:
                return
            self.busy = True
            self.error = ""
            self.last_set = ""
        threading.Thread(target=self._run_set, args=(zone,), daemon=True).start()

    def _run_set(self, zone: str) -> None:
        try:
            result = subprocess.run(
                ["sudo", "-n", self.helper, "set", zone],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if result.returncode != 0:
                msg = (result.stderr or result.stdout).strip().splitlines()
                self.error = msg[-1] if msg else f"exit {result.returncode}"
                log.warning("timezone set failed: %s", self.error)
            else:
                refresh_process_timezone()
                self.last_set = zone
                log.info("timezone set to %s", zone)
        except (OSError, subprocess.SubprocessError) as exc:
            self.error = str(exc)
            log.warning("timezone set failed: %s", exc)
        finally:
            self.busy = False
