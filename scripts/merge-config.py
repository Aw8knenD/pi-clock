#!/usr/bin/env python3
"""Merge a shipped config.yaml under a user's existing one.

User values win on conflict; missing keys (e.g. gesture / wifi) are filled
from the shipped file so README-documented knobs appear after an upgrade.

Output keeps the shipped file's comments and layout, with merged leaf values
substituted in place (so /opt/bedside-clock/config.yaml stays readable).
"""

from __future__ import annotations

import re
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

# key: value  (optional trailing comment). Captures indent, key, value, comment.
_LEAF_RE = re.compile(
    r"^(\s*)([A-Za-z_][\w]*)\s*:\s*(.+?)(\s+#.*)?\s*$"
)
_KEY_ONLY_RE = re.compile(r"^(\s*)([A-Za-z_][\w]*)\s*:\s*(#.*)?\s*$")


def deep_merge(base: dict, override: dict) -> dict:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def lookup(tree: dict, path: list[str]) -> Any:
    cur: Any = tree
    for part in path:
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def format_scalar(value: Any) -> str:
    """Match the style used in the commented package config.yaml."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        text = f"{value:g}"
        if "." not in text:
            text += ".0"
        return text
    if isinstance(value, list):
        # RGB triples and similar stay on one line: [8, 12, 18]
        inner = ", ".join(format_scalar(item) for item in value)
        return f"[{inner}]"
    if isinstance(value, str):
        if value == "":
            return '""'
        # Quote when YAML would misread the string.
        if (
            value != value.strip()
            or value.lower() in {"true", "false", "null", "yes", "no", "on", "off"}
            or value[:1] in "\"'`&*!|>%@{"
            or any(ch in value for ch in ":#[]{},")
            or value.startswith("- ")
        ):
            return yaml.dump(
                value,
                default_style='"',
                allow_unicode=True,
                width=10_000,
            ).strip()
        return value
    return yaml.dump(value, allow_unicode=True, width=10_000).strip()


def render_template(template: str, values: dict) -> str:
    """Rewrite leaf values in a commented YAML template from ``values``."""
    lines = template.splitlines(keepends=True)
    # Stack of (indent, key) for open mapping parents.
    stack: list[tuple[int, str]] = []
    out: list[str] = []

    for line in lines:
        stripped = line.lstrip(" \t")
        if not stripped or stripped.startswith("#"):
            out.append(line)
            continue

        indent = len(line) - len(stripped)

        # Pop parents that are no deeper than this line.
        while stack and stack[-1][0] >= indent:
            stack.pop()

        key_only = _KEY_ONLY_RE.match(line.rstrip("\n"))
        leaf = _LEAF_RE.match(line.rstrip("\n"))

        if key_only and (leaf is None or leaf.group(3).startswith("#")):
            # Nested mapping header: "day:" or "day:  # comment"
            key = key_only.group(2)
            stack.append((indent, key))
            out.append(line)
            continue

        if leaf:
            key = leaf.group(2)
            path = [k for _, k in stack] + [key]
            merged_val = lookup(values, path)
            # Nested dict keys appear as "key:" with no value — handled above.
            # Skip replacing if the merged value is itself a mapping (section).
            if merged_val is not None and not isinstance(merged_val, dict):
                formatted = format_scalar(merged_val)
                comment = leaf.group(4) or ""
                # Keep a readable gap before inline comments when present.
                if comment and not comment.startswith("  "):
                    # group(4) already includes leading whitespace before '#'
                    pass
                # Normalize spacing: value, then original comment (incl. leading spaces).
                if comment:
                    # Collapse to two spaces before '#' for alignment readability.
                    comment_text = comment.lstrip()
                    new_line = f"{leaf.group(1)}{key}: {formatted}  {comment_text}\n"
                else:
                    new_line = f"{leaf.group(1)}{key}: {formatted}\n"
                # Preserve original newline style if the line used \r\n (rare).
                if line.endswith("\r\n"):
                    new_line = new_line.rstrip("\n") + "\r\n"
                out.append(new_line)
                continue

            # Unknown / section-like leaf: keep as-is, but track if it opens a map.
            if isinstance(merged_val, dict):
                stack.append((indent, key))
            out.append(line)
            continue

        out.append(line)

    text = "".join(out)
    if not text.endswith("\n"):
        text += "\n"
    return text


def extras_tree(shipped: dict, merged: dict) -> dict:
    """Nested mapping of keys present in merged but not in shipped."""
    out: dict = {}
    for key, value in merged.items():
        if key not in shipped:
            out[key] = value
        elif isinstance(value, dict) and isinstance(shipped.get(key), dict):
            nested = extras_tree(shipped[key], value)
            if nested:
                out[key] = nested
    return out


def main() -> int:
    if len(sys.argv) != 4:
        print(
            f"usage: {sys.argv[0]} <shipped.yaml> <user.yaml> <out.yaml>",
            file=sys.stderr,
        )
        return 2
    shipped_path, user_path, out_path = map(Path, sys.argv[1:4])
    shipped_text = shipped_path.read_text(encoding="utf-8")
    shipped = yaml.safe_load(shipped_text) or {}
    user = yaml.safe_load(user_path.read_text(encoding="utf-8")) or {}
    if not isinstance(shipped, dict) or not isinstance(user, dict):
        print("config root must be a mapping", file=sys.stderr)
        return 1
    merged = deep_merge(shipped, user)
    body = render_template(shipped_text, merged)

    extras = extras_tree(shipped, merged)
    if extras:
        dump = yaml.safe_dump(
            extras,
            default_flow_style=False,
            sort_keys=False,
            allow_unicode=True,
        )
        body = (
            body.rstrip()
            + "\n\n# Extra keys from your previous config (not in the package template):\n"
            + dump
        )
        if not body.endswith("\n"):
            body += "\n"

    out_path.write_text(body, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
