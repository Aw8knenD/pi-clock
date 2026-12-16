"""Idle watch argument parsing (no touch hardware required)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from bedside_clock.idle_watch import main


class IdleWatchTests(unittest.TestCase):
    @patch("bedside_clock.idle_watch.run", return_value=0)
    def test_main_passes_seconds(self, run) -> None:
        self.assertEqual(main(["--seconds", "120"]), 0)
        run.assert_called_once_with(120.0)


if __name__ == "__main__":
    unittest.main()
