# Bedside clock (Raspberry Pi 3B + Waveshare 3.5″)

Fullscreen Python clock for a nightstand Pi: large time and date, warm dim night mode, starts on boot. Occasional Wi‑Fi is enough for NTP. No Docker, no NAS — just the Pi, the panel, and this app.

Target stack: **Raspberry Pi 3B + Waveshare 3.5″ LCD (F) + Raspberry Pi OS Lite (Trixie/Bookworm)**. No desktop — pygame renders off-screen and the app writes frames to the panel framebuffer (`/dev/fb1`).

![Day clock](docs/screenshots/clock-day.png)

## What you get

- **480×320** fullscreen UI (landscape) for the Waveshare 3.5″ panel
- **12- or 24-hour** time, weekday + date
- **Night mode** (default 22:00–07:00): warmer colors, software dim, optional backlight drop
- **Tap to peek**: brief day brightness when you touch the panel
- **`display.rotate`** (`90`/`270` landscape, `0`/`180` portrait) for your stand
- **Hidden gestures**: bottom-right wallet handoff; top-left Wi‑Fi; center long-press sets local timezone; bottom-left short tap shows home time (long-press sets home)
- **systemd** unit on `multi-user.target` (Lite)

## Using the clock

The panel is a nightstand clock first. Everyday actions are a tap or a hidden gesture so a bump in the dark does not change anything.

### Day, night, and peek

By day the clock uses the cool day palette. Between `night_mode.start` and `night_mode.end` it switches to the warm night palette and software-dims.

![Night clock](docs/screenshots/clock-night.png)

Tap anywhere on the clock face to **peek**: the UI brightens for `touch.peek_seconds` (default 30), then returns to night mode.

### Hidden touch zones

These boxes are **not** drawn on the real clock. They show where to touch, as you look at the landscape panel:

![Hidden touch zones](docs/screenshots/gesture-map.png)

| Zone | Gesture | What it does |
| --- | --- | --- |
| Top-left | Hold ~1.5 s, release, tap 3 times | Toggle Wi‑Fi |
| Bottom-right | Hold ~1.5 s, release, tap 3 times | Open wallet countdown |
| Center | Long-press ~1.5 s, then release | Set the **local** timezone |
| Bottom-left | Short tap | Show / hide **home** time |
| Bottom-left | Long-press ~1.5 s, then release | Set the **home** timezone |

A small ring fills while you hold. Lift early or drag out of the zone to cancel.

### Wi‑Fi

Hold + 3 taps in the **top-left** corner toggles the radio.

When Wi‑Fi turns on, a status screen shows the Pi hostname and IP so you can SSH in:

![Wi-Fi status](docs/screenshots/wifi-status.png)

Tap anywhere to close that screen. The clock then shows a red **Radios On** banner until Wi‑Fi turns itself off (`wifi.on_minutes`, default 30; `0` = stay on). NTP syncs while the radio is up. Repeat the gesture to turn Wi‑Fi off immediately.

### Local timezone

Long-press the **center**, release, then pick **Region → City**:

![Timezone regions](docs/screenshots/timezone-regions.png)

![Timezone cities](docs/screenshots/timezone-cities.png)

That sets the OS timezone. The clock and night mode follow at once. **Cancel** / **Back** are in the footer. This changes where you are now — useful when travelling.

### Home timezone (travel)

Leave the OS zone as local time at your destination. Keep **home** as a second clock:

- **Short tap** bottom-left → home time appears above the main clock and below the Radios On banner. Tap again to hide, or wait `home_timezone.show_seconds` (default 12).

![Home time and Radios On](docs/screenshots/clock-home-radios.png)

- **Long-press** bottom-left → the same Region / City picker, titled **Home timezone**. That stores home only; the OS timezone stays put.

![Home timezone picker](docs/screenshots/home-timezone-regions.png)

If home is not set yet, a short tap shows `Long-press corner to set home`.

### Wallet handoff

Needs PiWalletSV Pro with `piwallet-touch.service` installed and **disabled on boot** (`install.sh` does that if the unit exists).

Hold + 3 taps in the **bottom-right** corner. The clock shows a 10-second countdown, then stops, forces Wi‑Fi off, and starts the wallet:

![Wallet countdown](docs/screenshots/wallet-countdown.png)

After `gesture.wallet_idle_minutes` with no touch, the wallet stops and the clock returns. PiWalletSV’s own sleep timeout can fight that — turn it off in the wallet settings if the PIN screen comes back too soon.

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

Source of truth is **Cursor Origin** (not GitHub):

```bash
cd ~
git clone https://origin.cursor.com/44riverrd/pi-clock.git bedside-clock
cd bedside-clock
sudo ./scripts/install.sh
# Log out/in or reboot so video/input groups apply
sudo reboot
```

If `git clone` asks you to sign in, run `origin auth login` on the Pi first (or use an Origin credential / token your account already has). To retarget an old GitHub clone:

```bash
cd ~/pi-clock   # or ~/bedside-clock
git remote set-url origin https://origin.cursor.com/44riverrd/pi-clock.git
git fetch origin
git checkout main
git pull origin main
```

After reboot:

```bash
sudo systemctl start bedside-clock
sudo systemctl status bedside-clock
journalctl -u bedside-clock -f
```

Manual smoke test (over SSH; stop the service first so only one app drives the panel):

```bash
sudo systemctl stop bedside-clock
sudo -u "$USER" env SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  BEDSIDE_CLOCK_CONFIG=/opt/bedside-clock/config.yaml \
  /opt/bedside-clock/.venv/bin/bedside-clock -v
# Ctrl+C, then: sudo systemctl start bedside-clock
```

Re-running `install.sh` after a `git pull origin main` (from Origin) keeps your existing settings and **adds any new keys** (for example `gesture:` / `wifi:` / `timezone:` / `home_timezone:`) from the package. Your values win on conflict; the installed file keeps the same comments and layout as the package `config.yaml`.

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
| `touch.swap_xy` / `invert_x` / `invert_y` | Fix touch axes if `--touch-test` shows taps landing wrong |
| `gesture.*` | Hot corner, hold time, tap count, countdown, idle return, `handoff` |
| `wifi.*` | Wi‑Fi gesture corner, auto-off minutes, status-screen time, `banner` |
| `timezone.*` | Center long-press → Region / City scroller (`hold_seconds`, `center_size`) |
| `home_timezone.*` | Bottom-left short tap shows home time; long-press sets home zone |

LCD (F)’s framebuffer is native **320×480 portrait**. The clock draws a **480×320 landscape** UI and rotates it onto the panel (`rotate: 270` by default). If landscape looks upside-down on your stand, use `90`. For portrait, set `width: 320`, `height: 480`, and `rotate: 0` (or `180`).

```yaml
display:
  width: 480
  height: 320
  rotate: 270    # or 90
```

Then `sudo systemctl restart bedside-clock`.

### Touch test

If a gesture never arms, check that touches land where your finger is:

```bash
sudo systemctl stop bedside-clock
sudo -u "$USER" env SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  BEDSIDE_CLOCK_CONFIG=/opt/bedside-clock/config.yaml \
  /opt/bedside-clock/.venv/bin/bedside-clock --touch-test -v
```

A crosshair follows each touch and the hot zones are outlined. If the crosshair is mirrored or on the wrong axis, toggle `touch.invert_x`, `touch.invert_y` or `touch.swap_xy` in `/opt/bedside-clock/config.yaml` and try again. Ctrl+C to exit, then `sudo systemctl start bedside-clock`.

### Helpers

`install.sh` installs root-owned helpers and a narrow sudoers rule (`/etc/sudoers.d/bedside-clock`):

| Helper | Use |
| --- | --- |
| `sudo bedside-wifi on\|off` | Wi‑Fi radio |
| `sudo bedside-mode wallet\|clock` | Switch apps by hand |
| `sudo bedside-timezone get\|set Area/City` | OS timezone |

Turn radios off with the gesture, `sudo bedside-wifi off`, or `sudo rfkill block wifi` — **not** `dtoverlay=disable-wifi` in `config.txt`, which removes the radio until you edit the file and reboot. Bluetooth isn’t touched; to turn it off for good add `dtoverlay=disable-bt` to `/boot/firmware/config.txt`.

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

Set `gesture.handoff: false` to keep the wallet countdown only (no app switch). Disable timezone or home gestures with `timezone.gesture_enabled: false` or `home_timezone.enabled: false`.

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
bedside_clock/     # pygame UI, fb1 output, touch reader, gestures, backlight
config.yaml        # Defaults for 480×320 Waveshare LCD (F)
docs/screenshots/  # UI captures used in this README
run_clock.py       # Entry point
systemd/           # bedside-panel-on + bedside-clock services
scripts/           # install, panel-on, wifi/mode/timezone helpers
tests/             # Night mode, rotation, gesture, touch scaling
```

## Notes

- Designed for **OS Lite** with no desktop: the app writes frames straight to the panel framebuffer (`/dev/fb1`) and reads touch from `/dev/input`. Services run on `multi-user.target`.
- `install.sh` runs the service as the user who invoked `sudo`; override with `SERVICE_USER=youruser`.
- This project is standalone — it does not use Docker or depend on any WordPress/NAS setup.
- Screenshots are the 480×320 landscape UI as drawn on the panel.
