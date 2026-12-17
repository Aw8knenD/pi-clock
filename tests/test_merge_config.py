"""Tests for scripts/merge-config.py (comment-preserving merge)."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
MERGE_SCRIPT = ROOT / "scripts" / "merge-config.py"


def _load_merge_module():
    spec = importlib.util.spec_from_file_location("merge_config", MERGE_SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MergeConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.merge = _load_merge_module()

    def test_preserves_comments_and_user_values(self) -> None:
        shipped = ROOT / "config.yaml"
        shipped_text = shipped.read_text(encoding="utf-8")
        # Simulate the old uncommented /opt dump with a couple of local edits.
        user_data = yaml.safe_load(shipped_text)
        user_data["display"]["rotate"] = 90
        user_data["gesture"]["wallet_idle_minutes"] = 5
        user_data["wifi"]["banner"] = False

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            user_path = tmp_path / "user.yaml"
            out_path = tmp_path / "out.yaml"
            user_path.write_text(
                "# short header only\n"
                + yaml.safe_dump(user_data, default_flow_style=False, sort_keys=False),
                encoding="utf-8",
            )
            import sys

            old = sys.argv
            try:
                sys.argv = [
                    "merge-config.py",
                    str(shipped),
                    str(user_path),
                    str(out_path),
                ]
                self.assertEqual(self.merge.main(), 0)
            finally:
                sys.argv = old

            out_text = out_path.read_text(encoding="utf-8")
            self.assertIn("# Logical landscape UI", out_text)
            self.assertIn("# Hidden mode switch", out_text)
            self.assertIn('Red "Radios On" banner', out_text)
            self.assertIn("rotate: 90", out_text)
            self.assertIn("wallet_idle_minutes: 5", out_text)
            self.assertIn("banner: false", out_text)

            loaded = yaml.safe_load(out_text)
            self.assertEqual(loaded["display"]["rotate"], 90)
            self.assertEqual(loaded["gesture"]["wallet_idle_minutes"], 5)
            self.assertFalse(loaded["wifi"]["banner"])
            # Unchanged defaults still present
            self.assertEqual(loaded["display"]["width"], 480)
            self.assertEqual(loaded["gesture"]["taps"], 3)

    def test_format_scalar_styles(self) -> None:
        fmt = self.merge.format_scalar
        self.assertEqual(fmt(True), "true")
        self.assertEqual(fmt(False), "false")
        self.assertEqual(fmt(0.45), "0.45")
        self.assertEqual(fmt([8, 12, 18]), "[8, 12, 18]")
        self.assertEqual(fmt(""), '""')
        self.assertEqual(fmt("22:00"), '"22:00"')


if __name__ == "__main__":
    unittest.main()
