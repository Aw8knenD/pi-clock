#!/usr/bin/env python3
"""Merge a shipped config.yaml under a user's existing one.

User values win on conflict; missing keys (e.g. gesture / wifi) are filled
from the shipped file so README-documented knobs appear after an upgrade.
"""

from __future__ import annotations

import sys
from copy import deepcopy
from pathlib import Path

import yaml


def deep_merge(base: dict, override: dict) -> dict:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def main() -> int:
    if len(sys.argv) != 4:
        print(
            f"usage: {sys.argv[0]} <shipped.yaml> <user.yaml> <out.yaml>",
            file=sys.stderr,
        )
        return 2
    shipped_path, user_path, out_path = map(Path, sys.argv[1:4])
    shipped = yaml.safe_load(shipped_path.read_text(encoding="utf-8")) or {}
    user = yaml.safe_load(user_path.read_text(encoding="utf-8")) or {}
    if not isinstance(shipped, dict) or not isinstance(user, dict):
        print("config root must be a mapping", file=sys.stderr)
        return 1
    merged = deep_merge(shipped, user)
    header = (
        "# Bedside clock — Waveshare 3.5″ LCD (F) on Raspberry Pi 3B\n"
        "# Your previous settings were kept; new keys from the package were added.\n"
        "# See README.md for gesture / wifi / touch options.\n\n"
    )
    body = yaml.safe_dump(
        merged,
        default_flow_style=False,
        sort_keys=False,
        allow_unicode=True,
    )
    out_path.write_text(header + body, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
