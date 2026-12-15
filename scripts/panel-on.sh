#!/bin/sh
# Light the Waveshare 3.5″ LCD (F) and unblank its framebuffer.
# gpio-backlight often stays off until brightness/bl_power are written;
# the console may also leave fb1 blanked.
set -u

modprobe panel-mipi-dbi 2>/dev/null || true

for b in /sys/class/backlight/*; do
  [ -e "$b/brightness" ] || continue
  # bl_power: 0 = backlight power on (Waveshare LCD F often boots blank without this)
  echo 0 > "$b/bl_power" 2>/dev/null || true
  if [ -r "$b/max_brightness" ]; then
    cat "$b/max_brightness" > "$b/brightness" 2>/dev/null || true
  fi
done

for f in /sys/class/graphics/fb[0-9]*; do
  [ -r "$f/name" ] || continue
  name=$(cat "$f/name" 2>/dev/null || true)
  case $name in
    panel-mipi-dbi*)
      echo 0 > "$f/blank" 2>/dev/null || true
      ;;
  esac
done

exit 0
