#!/usr/bin/env bash
# Install bedside clock on Raspberry Pi OS (Bookworm/Bullseye) for user pi.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_DIR="${INSTALL_DIR:-/opt/bedside-clock}"
# Prefer the user who ran sudo (e.g. pi-clock), else pi, else first login user.
if [[ -z "${SERVICE_USER:-}" ]]; then
  if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
    SERVICE_USER="${SUDO_USER}"
  elif id -u pi >/dev/null 2>&1; then
    SERVICE_USER="pi"
  else
    SERVICE_USER="$(getent passwd 1000 | cut -d: -f1 || true)"
  fi
fi
if [[ -z "${SERVICE_USER}" ]]; then
  echo "Could not determine SERVICE_USER; set SERVICE_USER=youruser" >&2
  exit 1
fi

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run as root: sudo $0" >&2
  exit 1
fi
echo "==> Service user: ${SERVICE_USER}"

echo "==> Installing packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq \
  python3 \
  python3-venv \
  python3-pip \
  fonts-dejavu-core \
  libsdl2-2.0-0 \
  libsdl2-image-2.0-0 \
  libsdl2-mixer-2.0-0 \
  libsdl2-ttf-2.0-0 \
  libegl1 \
  libgbm1 \
  libdrm2 \
  libinput-tools \
  libglib2.0-0 \
  rfkill \
  tzdata

echo "==> Copying app to ${INSTALL_DIR}"
mkdir -p "${INSTALL_DIR}"
# Keep the installed config.yaml (local edits such as rotate) across reinstalls.
SAVED_CONFIG=""
if [[ -f "${INSTALL_DIR}/config.yaml" ]]; then
  SAVED_CONFIG="$(mktemp)"
  cp "${INSTALL_DIR}/config.yaml" "${SAVED_CONFIG}"
fi
if command -v rsync >/dev/null 2>&1; then
  rsync -a --delete \
    --exclude '.git' \
    --exclude '.venv' \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    --exclude 'home.zone' \
    "${ROOT}/" "${INSTALL_DIR}/"
else
  find "${INSTALL_DIR}" -mindepth 1 -maxdepth 1 ! -name '.venv' ! -name 'home.zone' -exec rm -rf {} +
  cp -a "${ROOT}/." "${INSTALL_DIR}/"
  rm -rf "${INSTALL_DIR}/.git" "${INSTALL_DIR}/.venv"
  find "${INSTALL_DIR}" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
fi
chown -R "${SERVICE_USER}:${SERVICE_USER}" "${INSTALL_DIR}"

echo "==> Creating venv and installing Python deps"
sudo -u "${SERVICE_USER}" python3 -m venv "${INSTALL_DIR}/.venv"
sudo -u "${SERVICE_USER}" "${INSTALL_DIR}/.venv/bin/pip" install --upgrade pip
sudo -u "${SERVICE_USER}" "${INSTALL_DIR}/.venv/bin/pip" install "${INSTALL_DIR}"

if [[ -n "${SAVED_CONFIG}" ]]; then
  echo "==> Merging previous config.yaml (your values win; new keys are added)"
  # After rsync the shipped file is in place; fold the saved user file over it.
  SHIPPED_CONFIG="$(mktemp)"
  cp "${INSTALL_DIR}/config.yaml" "${SHIPPED_CONFIG}"
  "${INSTALL_DIR}/.venv/bin/python" "${INSTALL_DIR}/scripts/merge-config.py" \
    "${SHIPPED_CONFIG}" "${SAVED_CONFIG}" "${INSTALL_DIR}/config.yaml"
  chown "${SERVICE_USER}:${SERVICE_USER}" "${INSTALL_DIR}/config.yaml"
  rm -f "${SAVED_CONFIG}" "${SHIPPED_CONFIG}"
fi

echo "==> Installing panel-on + clock systemd units (Lite / kmsdrm)"
chmod 0755 "${INSTALL_DIR}/scripts/panel-on.sh"
cp "${INSTALL_DIR}/systemd/bedside-panel-on.service" /etc/systemd/system/bedside-panel-on.service
sed "s/User=pi/User=${SERVICE_USER}/; s/Group=pi/Group=${SERVICE_USER}/; s|/home/pi/|/home/${SERVICE_USER}/|g" \
  "${INSTALL_DIR}/systemd/bedside-clock.service" \
  > /etc/systemd/system/bedside-clock.service
# Return-from-wallet timer (started on demand by bedside-mode; not enabled on boot).
cp "${INSTALL_DIR}/systemd/bedside-return-clock.service" /etc/systemd/system/bedside-return-clock.service
cp "${INSTALL_DIR}/systemd/bedside-return-clock.timer" /etc/systemd/system/bedside-return-clock.timer

# Allow the service user to open DRM/input devices for fullscreen + touch.
usermod -aG video,render,input "${SERVICE_USER}" 2>/dev/null || usermod -aG video,input "${SERVICE_USER}" || true

echo "==> Installing Wi‑Fi + mode-switch + timezone helpers"
# Root-owned copies: the app dir is owned by the service user, so sudo must not point there.
install -m 0755 -o root -g root "${INSTALL_DIR}/scripts/bedside-wifi" /usr/local/sbin/bedside-wifi
install -m 0755 -o root -g root "${INSTALL_DIR}/scripts/bedside-mode" /usr/local/sbin/bedside-mode
install -m 0755 -o root -g root "${INSTALL_DIR}/scripts/bedside-idle-watch" /usr/local/sbin/bedside-idle-watch
install -m 0755 -o root -g root "${INSTALL_DIR}/scripts/bedside-timezone" /usr/local/sbin/bedside-timezone
chmod 0755 "${INSTALL_DIR}/scripts/panel-on.sh" "${INSTALL_DIR}/scripts/bedside-idle-watch" \
  "${INSTALL_DIR}/scripts/bedside-timezone"
SUDOERS_TMP="$(mktemp)"
{
  printf '%s ALL=(root) NOPASSWD: /usr/local/sbin/bedside-wifi on, /usr/local/sbin/bedside-wifi off\n' \
    "${SERVICE_USER}"
  printf '%s ALL=(root) NOPASSWD: /usr/local/sbin/bedside-mode check, /usr/local/sbin/bedside-mode wallet, /usr/local/sbin/bedside-mode clock\n' \
    "${SERVICE_USER}"
  # Args include Area/Location (with '/'); helper validates against zoneinfo.
  printf '%s ALL=(root) NOPASSWD: /usr/local/sbin/bedside-timezone\n' \
    "${SERVICE_USER}"
} > "${SUDOERS_TMP}"
if visudo -cf "${SUDOERS_TMP}" >/dev/null; then
  install -m 0440 -o root -g root "${SUDOERS_TMP}" /etc/sudoers.d/bedside-clock
else
  echo "    sudoers rule failed validation; Wi‑Fi / wallet / timezone gestures will not work" >&2
fi
rm -f "${SUDOERS_TMP}"
touch /var/log/bedside-mode.log
chmod 0644 /var/log/bedside-mode.log

# Wallet must not steal boot from the clock when both are installed.
if systemctl list-unit-files piwallet-touch.service >/dev/null 2>&1; then
  systemctl disable piwallet-touch.service 2>/dev/null || true
  echo "    ensured piwallet-touch.service is disabled on boot (clock stays default)"
fi

# Ensure panel-mipi-dbi is loaded (modalias alone may not pull it in).
install -d -m 0755 /etc/modules-load.d
printf '%s\n' 'panel-mipi-dbi' > /etc/modules-load.d/bedside-panel.conf

systemctl daemon-reload
systemctl enable bedside-panel-on.service bedside-clock.service

# NTP / occasional Wi‑Fi is enough
if systemctl list-unit-files | grep -q '^systemd-timesyncd'; then
  systemctl enable --now systemd-timesyncd.service || true
fi

echo
echo "Installed for Raspberry Pi OS Lite (SDL kmsdrm)."
echo "Log out/in (or reboot) so group membership video/input applies, then:"
echo "  sudo systemctl start bedside-clock"
echo "  sudo systemctl status bedside-clock"
echo
echo "Edit settings: ${INSTALL_DIR}/config.yaml"
echo "Then: sudo systemctl restart bedside-clock"
