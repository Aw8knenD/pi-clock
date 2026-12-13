#!/usr/bin/env bash
# Keep the Waveshare panel awake under X11 / lightdm.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run as root: sudo $0" >&2
  exit 1
fi

SERVICE_USER="${SERVICE_USER:-pi}"
HOME_DIR="$(getent passwd "${SERVICE_USER}" | cut -d: -f6)"
AUTOSTART_DIR="${HOME_DIR}/.config/lxsession/LXDE-pi"
mkdir -p "${AUTOSTART_DIR}"

cat > "${AUTOSTART_DIR}/autostart" <<'EOF'
@lxpanel --profile LXDE-pi
@pcmanfm --desktop --profile LXDE-pi
@xset s off
@xset -dpms
@xset s noblank
EOF

# Also drop an XDG autostart for labwc / wayfire / newer Pi OS
XDG_DIR="${HOME_DIR}/.config/autostart"
mkdir -p "${XDG_DIR}"
cat > "${XDG_DIR}/disable-screen-blank.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Disable screen blank
Exec=sh -c "xset s off; xset -dpms; xset s noblank"
X-GNOME-Autostart-enabled=true
EOF

chown -R "${SERVICE_USER}:${SERVICE_USER}" "${HOME_DIR}/.config"
echo "Screen blanking disabled for ${SERVICE_USER}. Log out/in or reboot."
