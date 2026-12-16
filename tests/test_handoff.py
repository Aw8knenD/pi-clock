"""Wallet handoff helper launch (no systemd required)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from bedside_clock.handoff import switch_to_wallet


class HandoffTests(unittest.TestCase):
    @patch("bedside_clock.handoff.subprocess.Popen")
    def test_launches_detached(self, popen: MagicMock) -> None:
        ok, err = switch_to_wallet("/tmp/fake-bedside-mode")
        self.assertTrue(ok)
        self.assertEqual(err, "")
        popen.assert_called_once()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], ["sudo", "-n", "/tmp/fake-bedside-mode", "wallet"])
        self.assertTrue(kwargs.get("start_new_session"))

    @patch("bedside_clock.handoff.subprocess.Popen", side_effect=OSError("no sudo"))
    def test_reports_oserror(self, _popen: MagicMock) -> None:
        ok, err = switch_to_wallet()
        self.assertFalse(ok)
        self.assertIn("no sudo", err)


if __name__ == "__main__":
    unittest.main()
