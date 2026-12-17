"""Load / persist the travel 'home' timezone (does not change the OS zone)."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bedside_clock.timezone import display_city, split_zone


def home_zone_path(config_path: Path | None) -> Path | None:
    if config_path is None:
        return None
    return Path(config_path).with_name("home.zone")


def load_home_zone(config_path: Path | None, config_value: str = "") -> str:
    """Sidecar ``home.zone`` wins; else ``home_timezone.zone`` from config."""
    side = home_zone_path(config_path)
    if side is not None and side.is_file():
        text = side.read_text(encoding="utf-8").strip().splitlines()
        if text and "/" in text[0]:
            return text[0].strip()
    value = (config_value or "").strip()
    return value if "/" in value else ""


def save_home_zone(config_path: Path | None, zone: str) -> None:
    """Write sidecar and update ``home_timezone.zone`` in config when possible."""
    zone = zone.strip()
    if "/" not in zone:
        raise ValueError(f"invalid home zone: {zone!r}")
    side = home_zone_path(config_path)
    if side is not None:
        side.write_text(zone + "\n", encoding="utf-8")
    if config_path is not None and Path(config_path).is_file():
        _update_config_home_zone(Path(config_path), zone)


def _update_config_home_zone(path: Path, zone: str) -> None:
    text = path.read_text(encoding="utf-8")
    # Prefer an in-place leaf replace so comments stay put.
    pattern = re.compile(
        r"(^home_timezone:\n(?:^[ \t]+.*\n)*?^[ \t]+zone:\s*)([^\n#]*)(.*)$",
        re.MULTILINE,
    )
    if pattern.search(text):
        updated = pattern.sub(rf"\g<1>{zone}\3", text, count=1)
        path.write_text(updated, encoding="utf-8")
        return
    if re.search(r"^home_timezone:\s*$", text, re.MULTILINE):
        updated = re.sub(
            r"(^home_timezone:\s*\n)",
            rf"\1  zone: {zone}\n",
            text,
            count=1,
            flags=re.MULTILINE,
        )
        path.write_text(updated, encoding="utf-8")
        return
    if re.search(r"^home_timezone:", text, re.MULTILINE):
        # Section exists in a shape we don't rewrite; sidecar already has the value.
        return
    path.write_text(
        text.rstrip()
        + "\n\nhome_timezone:\n"
        + f"  zone: {zone}\n",
        encoding="utf-8",
    )


def home_now(zone: str, when: datetime | None = None) -> datetime | None:
    """Wall time in ``zone`` for ``when`` (default: now, local)."""
    if not zone or "/" not in zone:
        return None
    try:
        tz = ZoneInfo(zone)
    except ZoneInfoNotFoundError:
        return None
    base = when if when is not None else datetime.now().astimezone()
    if base.tzinfo is None:
        base = base.astimezone()
    return base.astimezone(tz)


def home_label(zone: str) -> str:
    if not zone:
        return "Home"
    _, city = split_zone(zone)
    return display_city(city.split("/")[-1])
