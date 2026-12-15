# Bedside clock (Raspberry Pi 3B + Waveshare 3.5″)

Fullscreen Python clock for a nightstand Pi: large time and date, warm dim night mode, starts on boot. Occasional Wi‑Fi is enough for NTP. No Docker, no NAS — just the Pi, the panel, and this app.

Target stack: **Raspberry Pi 3B + Waveshare 3.5″ LCD (F) + Raspberry Pi OS Lite (Trixie/Bookworm)**. No desktop — pygame draws via **KMS/DRM**.

## What you get

- **480×320** fullscreen UI (landscape) for the Waveshare 3.5″ panel
- **12- or 24-hour** time, weekday + date
- **Night mode** (default 22:00–07:00): warmer colors, software dim, optional backlight drop
- **Tap to peek**: brief day brightness when you touch the panel
- **`display.rotate: 180`** for upside-down stand mounts
- **systemd** unit on `multi-user.target` (Lite)

## Hardware

| Piece | Notes |
| --- | --- |
| Raspberry Pi 3B | OS Lite 64-bit (Trixie recommended) |
| Waveshare 3.5″ LCD **(F)** | ST7796S + GT911 capacitive touch |
| Power | Official 5V / 2.5A supply |

### 1. Confirm the panel before installing the clock

SSH into the Pi and run:

```bash
hostnamectl
ls -l /dev/dri /dev/fb* 2>/dev/null
ls /sys/class/backlight 2>/dev/null
libinput list-devices 2>/dev/null | head -40
```

You want a DRM device (`/dev/dri/card*`) and ideally a backlight + touch device. If the LCD is blank or still only HDMI, bring up the **LCD (F)** overlays first (Waveshare’s LCD F wiki, or the same `mipi-dbi-spi` / `goodix` path PiWalletSV Pro uses). Do **not** use old `LCD35-show` scripts meant for other 3.5″ models unless Waveshare’s F guide says so.

Set timezone (clock uses the OS local time):

```bash
sudo timedatectl set-timezone America/Los_Angeles   # your zone
sudo timedatectl set-ntp true
```

### 2. Install the clock

```bash
cd ~
git clone https://github.com/Aw8knenD/pi-clock.git bedside-clock
cd bedside-clock
sudo ./scripts/install.sh
# Log out/in or reboot so video/input groups apply
sudo reboot
```

After reboot:

```bash
sudo systemctl start bedside-clock
sudo systemctl status bedside-clock
journalctl -u bedside-clock -f
```

Manual smoke test (on the Pi console / SSH):

```bash
cd /opt/bedside-clock
sudo -u pi env SDL_VIDEODRIVER=kmsdrm SDL_AUDIODRIVER=dummy \
  /opt/bedside-clock/.venv/bin/bedside-clock -v
```

(`disable-screensaver.sh` is only for desktop images — skip it on Lite.)

## Configure

Edit `/opt/bedside-clock/config.yaml` (or `config.yaml` in the repo for local runs), then restart the service.

Useful knobs:

| Key | Purpose |
| --- | --- |
| `display.rotate` | `90`/`270` landscape on LCD (F); `0`/`180` portrait; touch remapped |
| `night_mode.start` / `end` | Local times for dim mode (may span midnight) |
| `night_mode.dim_factor` | Extra software dim at night (`0.0`–`1.0`) |
| `backlight.mode` | `waveshare`, `sysfs`, or `none` |
| `backlight.day_level` / `night_level` | Panel brightness when a backlight path exists |
| `time_format.hour` | `12` or `24` |
| `touch.peek_seconds` | Tap brightens for N seconds (`0` = off) |

LCD (F)’s framebuffer is native **320×480 portrait**. The clock draws a **480×320 landscape** UI and rotates it onto the panel (`rotate: 90` by default). If landscape looks upside-down on your stand, use `270`. For portrait, set `width: 320`, `height: 480`, and `rotate: 0` (or `180`).

```yaml
display:
  width: 480
  height: 320
  rotate: 90    # or 270
```

Then `sudo systemctl restart bedside-clock`.

If backlight does not dim, find a writable brightness node and point config at it:

```bash
ls /sys/class/backlight/*/brightness
```

```yaml
backlight:
  mode: sysfs
  sysfs_path: /sys/class/backlight/soc:backlight/brightness
  max_value: 100
  day_level: 100
  night_level: 15
```

## Run manually (debug)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run_clock.py --windowed -v
```

Quit with `Esc` or `q`.

Headless smoke (no panel):

```bash
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy python run_clock.py --windowed
```

## Layout on disk

```
bedside_clock/     # Python package (pygame UI + backlight)
config.yaml        # Defaults for 480×320 Waveshare
run_clock.py       # Entry point
systemd/           # bedside-clock.service
scripts/           # install + disable screensaver
tests/             # Night-mode unit tests
```

## Notes

- Designed for **X11 / Pi desktop** (`DISPLAY=:0`). The systemd unit waits on `graphical.target`.
- If your username is not `pi`, set `SERVICE_USER=youruser` when running the install scripts and adjust the unit if needed.
- This project is standalone — it does not use Docker or depend on any WordPress/NAS setup.
