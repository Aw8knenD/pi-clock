"""Wallet handoff helper launch (no systemd required)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from bedside_clock.handoff import switch_to_wallet


class HandoffTests(unittest.TestCase):
    @patch("bedside_clock.handoff.Path.is_file", return_value=True)
    @patch("bedside_clock.handoff.subprocess.Popen")
    @patch("bedside_clock.handoff.subprocess.run")
    def test_launches_detached_after_check(
        self, run: MagicMock, popen: MagicMock, _is_file: MagicMock
    ) -> None:
        run.return_value = MagicMock(returncode=0, stdout="ok\n", stderr="")
        ok, err = switch_to_wallet("/tmp/fake-bedside-mode")
        self.assertTrue(ok)
        self.assertEqual(err, "")
        run.assert_called_once()
        self.assertEqual(
            run.call_args.args[0],
            ["sudo", "-n", "/tmp/fake-bedside-mode", "check"],
        )
        popen.assert_called_once()
        self.assertEqual(
            popen.call_args.args[0],
            ["sudo", "-n", "/tmp/fake-bedside-mode", "wallet"],
        )
        self.assertTrue(popen.call_args.kwargs.get("start_new_session"))

    @patch("bedside_clock.handoff.Path.is_file", return_value=True)
    @patch("bedside_clock.handoff.subprocess.Popen")
    @patch("bedside_clock.handoff.subprocess.run")
    def test_check_failure_blocks_handoff(
        self, run: MagicMock, popen: MagicMock, _is_file: MagicMock
    ) -> None:
        run.return_value = MagicMock(
            returncode=1, stdout="", stderr="unit missing: piwallet-touch.service\n"
        )
        ok, err = switch_to_wallet()
        self.assertFalse(ok)
        self.assertIn("unit missing", err)
        popen.assert_not_called()

    @patch("bedside_clock.handoff.Path.is_file", return_value=False)
    def test_missing_helper(self, _is_file: MagicMock) -> None:
        ok, err = switch_to_wallet("/tmp/missing")
        self.assertFalse(ok)
        self.assertIn("missing helper", err)


if __name__ == "__main__":
    unittest.main()
