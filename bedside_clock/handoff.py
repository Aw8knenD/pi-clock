"""Switch to PiWalletSV Pro via the root-owned bedside-mode helper."""

from __future__ import annotations

import logging
import subprocess

log = logging.getLogger(__name__)

HELPER = "/usr/local/sbin/bedside-mode"


def switch_to_wallet(helper: str = HELPER) -> tuple[bool, str]:
    """Start the handoff helper detached and return immediately.

    The helper turns Wi‑Fi off, waits for this clock process to exit, then
    starts ``piwallet-touch`` and schedules the return-to-clock timer.
    Must not block on ``systemctl stop bedside-clock`` (that would deadlock).
    """
    try:
        subprocess.Popen(
            ["sudo", "-n", helper, "wallet"],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
    except OSError as exc:
        log.warning("Wallet handoff failed: %s", exc)
        return False, str(exc)
    log.info("Wallet handoff helper launched")
    return True, ""
