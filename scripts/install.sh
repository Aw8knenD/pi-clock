#!/usr/bin/env bash
# Install bedside clock on Raspberry Pi OS (Bookworm/Bullseye) for user pi.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_DIR="${INSTALL_DIR:-/opt/bedside-clock}"
SERVICE_USER="${SERVICE_USER:-pi}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run as root: sudo $0" >&2
  exit 1
fi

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
  libglib2.0-0

echo "==> Copying app to ${INSTALL_DIR}"
mkdir -p "${INSTALL_DIR}"
if command -v rsync >/dev/null 2>&1; then
  rsync -a --delete \
    --exclude '.git' \
    --exclude '.venv' \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    "${ROOT}/" "${INSTALL_DIR}/"
else
  find "${INSTALL_DIR}" -mindepth 1 -maxdepth 1 ! -name '.venv' -exec rm -rf {} +
  cp -a "${ROOT}/." "${INSTALL_DIR}/"
  rm -rf "${INSTALL_DIR}/.git" "${INSTALL_DIR}/.venv"
  find "${INSTALL_DIR}" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
fi

chown -R "${SERVICE_USER}:${SERVICE_USER}" "${INSTALL_DIR}"

echo "==> Creating venv and installing Python deps"
sudo -u "${SERVICE_USER}" python3 -m venv "${INSTALL_DIR}/.venv"
sudo -u "${SERVICE_USER}" "${INSTALL_DIR}/.venv/bin/pip" install --upgrade pip
sudo -u "${SERVICE_USER}" "${INSTALL_DIR}/.venv/bin/pip" install "${INSTALL_DIR}"

echo "==> Installing systemd unit (Lite / multi-user, kmsdrm)"
sed "s/User=pi/User=${SERVICE_USER}/; s/Group=pi/Group=${SERVICE_USER}/; s|/home/pi/|/home/${SERVICE_USER}/|g" \
  "${INSTALL_DIR}/systemd/bedside-clock.service" \
  > /etc/systemd/system/bedside-clock.service

# Allow the service user to open DRM/input devices for fullscreen + touch.
usermod -aG video,render,input "${SERVICE_USER}" 2>/dev/null || usermod -aG video,input "${SERVICE_USER}" || true

systemctl daemon-reload
systemctl enable bedside-clock.service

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
