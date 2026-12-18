"""Switch to PiWalletSV Pro via the root-owned bedside-mode helper."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

HELPER = "/usr/local/sbin/bedside-mode"
ERR_FILE = Path("/run/bedside-mode-error")


def last_error(*, consume: bool = False) -> str:
    try:
        text = ERR_FILE.read_text(encoding="utf-8").strip()
        if consume:
            try:
                ERR_FILE.unlink()
            except OSError:
                pass
        return text[:120] if text else ""
    except OSError:
        return ""


def switch_to_wallet(helper: str = HELPER) -> tuple[bool, str]:
    """Preflight, then start the handoff helper detached.

    The helper turns Wi‑Fi and Bluetooth off, waits for this clock process
    to exit, then starts ``piwallet-touch`` and schedules the return-to-clock
    timer. Bluetooth stays off when the clock returns.
    Must not block on ``systemctl stop bedside-clock`` (that would deadlock).
    """
    if not Path(helper).is_file():
        return False, f"missing helper {helper} — run install.sh"

    try:
        check = subprocess.run(
            ["sudo", "-n", helper, "check"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Wallet handoff preflight failed: %s", exc)
        return False, str(exc)

    if check.returncode != 0:
        msg = (check.stderr or check.stdout or last_error() or "bedside-mode check failed")
        msg = msg.strip().splitlines()
        err = msg[-1] if msg else "bedside-mode check failed"
        log.warning("Wallet handoff preflight failed: %s", err)
        return False, err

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
