# Bedside clock (Raspberry Pi 3B + Waveshare 3.5″)

Fullscreen Python clock for a nightstand Pi: large time and date, warm dim night mode, starts on boot. Occasional Wi‑Fi is enough for NTP. No Docker, no NAS — just the Pi, the panel, and this app.

Target stack: **Raspberry Pi 3B + Waveshare 3.5″ LCD (F) + Raspberry Pi OS Lite (Trixie/Bookworm)**. No desktop — pygame renders off-screen and the app writes frames to the panel framebuffer (`/dev/fb1`).

## What you get

- **480×320** fullscreen UI (landscape) for the Waveshare 3.5″ panel
- **12- or 24-hour** time, weekday + date
- **Night mode** (default 22:00–07:00): warmer colors, software dim, optional backlight drop
- **Tap to peek**: brief day brightness when you touch the panel
- **`display.rotate`** (`90`/`270` landscape, `0`/`180` portrait) for your stand
- **Hidden gestures**: bottom-right wallet handoff; top-left Wi‑Fi; center long-press sets local timezone; bottom-left short tap shows home time (long-press sets home)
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

Re-running `install.sh` after a `git pull origin main` (from Origin) keeps your existing settings and **adds any new keys** (for example `gesture:` / `wifi:` / `timezone:`) from the package. Your values win on conflict; the installed file keeps the same comments and layout as the package `config.yaml`.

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

## Hidden mode-switch gesture (wallet handoff)

Requires PiWalletSV Pro installed with `piwallet-touch.service` present, but **disabled on boot** so the clock stays the default (`install.sh` disables it if found).

On the clock, in the **bottom-right corner as you see it**:

1. **Hold** your finger there ~1.5 s — a small ring fills in. Release.
2. Within 3 s, **tap the same corner 3 times** — dots fill per tap.
3. An **“Opening wallet”** screen counts down **10 s** and explains that the bedside clock will resume after a touchscreen **idle** timeout (`gesture.wallet_idle_minutes`).
4. Then the clock exits, Wi‑Fi is forced off, and `piwallet-touch` starts. A background **touch idle watch** (`bedside-idle-watch`) resets on every touch; after `wallet_idle_minutes` with no touch it stops the wallet and brings the clock back.

Note: PiWalletSV may blank the panel and show the PIN again on its **own** sleep timeout — turn that off in the wallet settings if it fights the bedside handback. Handback is confirmed when `systemctl is-active bedside-clock` is `active` and `piwallet-touch` is `inactive`.

Lifting early, dragging out of the corner, tapping elsewhere, or waiting too long cancels silently. Set `gesture.handoff: false` to keep the countdown-only behaviour. Manual switch: `sudo bedside-mode wallet` / `sudo bedside-mode clock`.

### Touch test

If the gesture never arms, check that touches land where your finger is:

```bash
sudo systemctl stop bedside-clock
sudo -u "$USER" env SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  BEDSIDE_CLOCK_CONFIG=/opt/bedside-clock/config.yaml \
  /opt/bedside-clock/.venv/bin/bedside-clock --touch-test -v
```

A crosshair follows each touch and the hot corners are outlined. If the crosshair is mirrored or on the wrong axis, toggle `touch.invert_x`, `touch.invert_y` or `touch.swap_xy` in `/opt/bedside-clock/config.yaml` and try again. Ctrl+C to exit, then `sudo systemctl start bedside-clock`.

## Wi‑Fi gesture (top-left)

The same hold + 3 taps in the **top-left corner** toggles the Wi‑Fi radio:

- **Off → on:** a status screen shows `pi-clock.local` and the Pi’s IP so you can SSH in. Wi‑Fi turns itself off again after `wifi.on_minutes` (default 30; `0` = stay on). While it’s on, the clock shows a red **Radios On** banner across the top (`wifi.banner: false` to hide it). NTP syncs automatically while it’s on.
- **On → off:** blocks the radio immediately.

Tap anywhere to close the status screen. The radio state survives reboots, so the gesture is also how you go “radios off” day to day.

`install.sh` puts a root-owned helper at `/usr/local/sbin/bedside-wifi` and a sudo rule (`/etc/sudoers.d/bedside-clock`) that lets the clock run only `bedside-wifi on` / `off`. You can use it by hand too: `sudo bedside-wifi off`.

Turn radios off with the gesture, `sudo bedside-wifi off`, or `sudo rfkill block wifi` — **not** `dtoverlay=disable-wifi` in `config.txt`, which removes the radio until you edit the file and reboot. Bluetooth isn’t touched; to turn it off for good add `dtoverlay=disable-bt` to `/boot/firmware/config.txt`.

## Timezone (center long-press)

Long-press the **center** of the screen (~1.5 s — a ring fills in), then release:

1. A **Region** list appears (scroll / tap).
2. Tap a region → **City** list (Back returns to regions).
3. Tap a city → sets the OS timezone via `timedatectl` (`bedside-timezone` helper). The clock and night mode follow immediately.

Cancel from the footer, or tap to dismiss the confirmation. Disable with `timezone.gesture_enabled: false`. Manual: `sudo bedside-timezone get` / `sudo bedside-timezone set Europe/London`.

## Home timezone (travel — bottom-left)

For trips where the clock’s OS zone is local to where you are:

- **Short tap** the **bottom-left** corner → show home time as a line **above the main clock** and **below** the Radios On banner (`Home · City · 9:41 AM`). Tap again to hide, or wait `home_timezone.show_seconds` (default 12).
- **Long-press** the same corner → same Region / City picker, but it only sets the **home** zone (OS timezone unchanged). Stored in `home.zone` next to the config (and `home_timezone.zone` when the file has that key).

Disable with `home_timezone.enabled: false`.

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
bedside_clock/     # pygame UI, fb1 output, touch reader, corner gesture, backlight
config.yaml        # Defaults for 480×320 Waveshare LCD (F)
run_clock.py       # Entry point
systemd/           # bedside-panel-on + bedside-clock services
scripts/           # install, panel-on, wifi/mode/timezone helpers
tests/             # Night mode, rotation, gesture, touch scaling
```

## Notes

- Designed for **OS Lite** with no desktop: the app writes frames straight to the panel framebuffer (`/dev/fb1`) and reads touch from `/dev/input`. Services run on `multi-user.target`.
- `install.sh` runs the service as the user who invoked `sudo`; override with `SERVICE_USER=youruser`.
- This project is standalone — it does not use Docker or depend on any WordPress/NAS setup.
