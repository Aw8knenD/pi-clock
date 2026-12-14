# Bedside clock (Raspberry Pi 3B + Waveshare 3.5″)

Fullscreen Python clock for a nightstand Pi: large time and date, warm dim night mode, starts on boot. Occasional Wi‑Fi is enough for NTP. No Docker, no NAS — just the Pi, the panel, and this app.

## What you get

- **480×320** fullscreen UI sized for Waveshare 3.5″ HDMI/SPI LCDs
- **12- or 24-hour** time, weekday + date
- **Night mode** (default 22:00–07:00): warmer colors, software dim, optional backlight drop
- **Tap to peek**: brief day brightness when you touch the panel
- **systemd** unit so it comes up with the desktop

## Hardware

| Piece | Notes |
| --- | --- |
| Raspberry Pi 3B | Pi OS Bookworm or Bullseye with desktop |
| Waveshare 3.5″ LCD | 480×320; install Waveshare’s LCD driver first |
| Power | Official 5V supply; keep the panel cable seated |

### Waveshare panel driver

Follow Waveshare’s guide for your exact 3.5″ model (SPI or HDMI). Typical SPI flow on Raspberry Pi OS:

```bash
sudo apt update
sudo apt install -y git
git clone https://github.com/waveshare/LCD-show.git
cd LCD-show
# Pick the script that matches your panel, e.g.:
sudo ./LCD35-show
```

That reboot configures the framebuffer/X rotation for 480×320. Confirm the desktop fills the panel before installing the clock.

Set timezone (clock uses the OS local time):

```bash
sudo timedatectl set-timezone America/Los_Angeles   # your zone
sudo timedatectl set-ntp true
```

Wi‑Fi can be intermittent; `systemd-timesyncd` will correct the clock when the Pi is online.

## Install on the Pi

1. In Cursor, create a GitHub/Origin repository for this project (use the **Create repo** control on the agent/project view if you have not already).
2. Copy the clone URL from that repo page.
3. On the Pi (user with `sudo`):

```bash
cd /home/pi
git clone YOUR_REPO_URL bedside-clock
cd bedside-clock
sudo ./scripts/install.sh
sudo ./scripts/disable-screensaver.sh
sudo systemctl start bedside-clock
```

Replace `YOUR_REPO_URL` with the HTTPS or SSH URL from the repo you created (for example `https://github.com/you/bedside-clock.git`).

The app lives in `/opt/bedside-clock`. Enable/start:

```bash
sudo systemctl enable --now bedside-clock
sudo systemctl status bedside-clock
```

Logs:

```bash
journalctl -u bedside-clock -f
```

## Configure

Edit `/opt/bedside-clock/config.yaml` (or `config.yaml` in the repo for local runs), then restart the service.

Useful knobs:

| Key | Purpose |
| --- | --- |
| `display.rotate` | `0` or `180` — flip the UI for stand orientation (touch remapped) |
| `night_mode.start` / `end` | Local times for dim mode (may span midnight) |
| `night_mode.dim_factor` | Extra software dim at night (`0.0`–`1.0`) |
| `backlight.mode` | `waveshare`, `sysfs`, or `none` |
| `backlight.day_level` / `night_level` | Panel brightness when a backlight path exists |
| `time_format.hour` | `12` or `24` |
| `touch.peek_seconds` | Tap brightens for N seconds (`0` = off) |

If your 3D-printed stand mounts the panel upside-down relative to the ribbon/cable, set:

```yaml
display:
  rotate: 180
```

Then `sudo systemctl restart bedside-clock`. Prefer this app setting over rotating the whole OS desktop so the clock and a later wallet handoff can disagree on orientation independently if needed.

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
