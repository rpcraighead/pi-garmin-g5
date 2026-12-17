# Pi-Garmin-G5 — Standalone Raspberry Pi 3 Garmin G5 (PFD & HSI) for X-Plane 12

Turn a **Raspberry Pi 3** + **RealSimGear G5** (or any 640×480 HDMI monitor) into a completely standalone **Garmin G5 Electronic Flight Instrument** for **X-Plane 12** over Wi-Fi/Ethernet UDP—with **zero X-Plane plugins**, **zero extra Windows GPU DisplayPorts**, and **zero Air Manager licenses** required.

Tested on real Raspberry Pi 3 (`armv7l`, Raspberry Pi OS Lite Trixie) driving a RealSimGear G5v2 directly over HDMI (`/dev/fb0`) and USB serial (`/dev/ttyACM0`) at **`~25 FPS` (`40.46 ms/frame`)** in pure Python + Pygame.


For a G5 bezel connected directly to a Windows or Linux PC, see [G5 Desktop](README-desktop.md). The Pi setup below is unchanged.
---

## Architecture and verification

X-Plane sends UDP flight data to the renderer. The Pi drives the display over HDMI and reads bezel controls over USB serial. The offline demo checks rendering without a simulator; check simulator data and bezel inputs separately before relying on a live setup. The approximately 25 FPS result above applies to the tested Pi 3, not all hardware or the desktop port.

Keep the UDP feed on a trusted simulator LAN. Replace the documentation-only address `192.0.2.10` in the sample with your simulator host locally.

## Screenshots (Native `640×480`)

| PFD Attitude + Autopilot Scoreboard | HSI (GPS Mode + Wind + Bearing) |
|---|---|
| ![G5 PFD Climb](docs/g5_pfd_climb.png) | ![G5 HSI GPS](docs/g5_hsi_gps.png) |

| HSI (VLOC1 Green + Glideslope) | 8-Item Knob Menu (`PFD`/`HSI`/Bugs/Bearings) |
|---|---|
| ![G5 HSI VLOC](docs/g5_hsi_vloc.png) | ![G5 Knob Menu](docs/g5_knob_menu.png) |

---

## Features & Garmin G5 Symbology (`190-01112-12`)

- **Zero-Plugin X-Plane 12 Integration:** Subscribes directly to **40 native X-Plane 12 UDP `RREF` datarefs** (port `49000`) and sends native `CMND` increments back to X-Plane.
- **High-Legibility 3.5" Cockpit Typography:** Bold `16–38 px` readouts, thick vectors, and high-contrast colors tuned specifically for physical `640×480` cockpit bezels.
- **PFD Attitude Page:**
  - Full-bleed sky/ground attitude horizon behind **translucent airspeed, altitude, heading, and autopilot tapes**.
  - **Rolling-drum** digits on both airspeed (`1 kt` wheel) and Garmin step-cutout altimeter (`20 ft` wheel) + `Vne` red warning fill.
  - POH color V-speed arcs (`Red`, `White flap`, `Green`, `Yellow`, `Vne`) & customizable V-speed bugs (`R`, `X`, `G`, `Y`) via [aircraft_profiles.json](aircraft_profiles.json).
  - **6-second Magenta Airspeed Trend Vector**, **`TAS`**, **`GS`**, **`OAT`**, **`BARO`**, **`ALT` bug**, and **VSI trend bar** with digital readout.
  - **Top Heading/Track Tape** with **Magenta Ground Track Diamond**, cyan heading bug, white lubber, and magenta **Turn Rate Bar**.
  - **Autopilot Scoreboard** (`HDG`/`NAV`/`LOC`/`GPS`, `AP`, `FD`, `ALT`/`VS`/`GS`/`ALTS`), **Single-Cue Magenta Flight Director V-Bar**, and **Power/Battery Status Icon**.
  - Iconic **lower-center White Slip/Skid Ball-in-Tube**.
- **HSI Page:**
  - Dynamic **Magenta (`GPS` / `GPS2`)** and **Green (`VLOC1` / `VLOC2`)** CDI, course arrow, TO/FROM triangle, glideslope/VNAV diamond, and `DIST` NM box.
  - Rotating **Wind Vector Arrow + Speed** box, **Dashed Magenta Ground Track Line + Outer Triangle**, and **White Inner Bearing Separation Ring**.
  - Toggleable **Cyan Bearing Pointers 1 & 2** (`NAV1`, `NAV2`, or `GPS`).
- **RealSimGear G5 USB Knob Support (`/dev/ttyACM*`):**
  - **Press Knob:** Opens the `G5 MENU` (`PFD | HSI | BARO | HDG | ALT | OBS | B1 | B2`), pre-selecting the opposite page so a quick double-press toggles **PFD ↔ HSI**.
  - **Power Button:** Instant **PFD ↔ HSI** page toggle.
  - **Rotate Knob:** Adjusts `BARO`, `HDG`, `ALT`, or `OBS` over X-Plane UDP.
- **Standalone HTTP + UDP Page Switcher:** Secondary switcher at `http://<pi-host>:8085/` and UDP port `49005` (`PFD`, `HSI`, `TOGGLE`).
- **Boot Auto-Start & 10 s Screensaver Demo Mode:**
  - Runs at boot via `garmin-g5.service` straight to Linux console `/dev/fb0` (no X11/Wayland desktop overhead required).
  - Automatically enters a smooth 76-second Cessna 172S **DEMO** flight routine cycling **PFD ↔ HSI every 10 seconds** when X-Plane isn't running, snapping instantly back to live instruments as soon as UDP data arrives.

---

## Hardware Wiring (Zero Cables to Windows PC Needed)

1. Connect the **RealSimGear G5 HDMI** and **RealSimGear G5 USB** cables directly into your **Raspberry Pi 3**.
2. Connect the Pi 3 and your **X-Plane 12 Windows/Linux PC** to the same local network (Wi-Fi or Ethernet).
3. On your X-Plane PC, allow inbound UDP port `49000` (if using a firewall, ensure X-Plane's `Data Output` / `RREF` UDP listener on `49000` is reachable from your Pi's subnet).

---

## Installation on Raspberry Pi 3

### 1. Copy onto your Pi
```bash
git clone https://github.com/rpcraighead/pi-garmin-g5.git ~/pi-garmin-g5
cd ~/pi-garmin-g5
```

### 2. Configure your X-Plane 12 PC IP in `config.json`
Edit `config.json` and set `"xplane_host"` to the LAN IP of the PC running X-Plane 12:
```json
{
  "xplane_host": "192.0.2.10",
  "xplane_port": 49000
}
```

### 3. Run the installer (installs packages & enables auto-start at boot)
```bash
chmod +x install_pi3.sh
./install_pi3.sh
```

> **Note for Raspberry Pi OS Lite (`vc4-kms-v3d`):**
> Add `video=HDMI-A-1:640x480@60D` to the single line in `/boot/firmware/cmdline.txt` if your G5 bezel powers on slightly after the Pi 3 so KMS initializes `640×480@60Hz` cleanly at cold boot.

---

## Aircraft V-Speed Profiles & CLI Options

Switch built-in POH V-speed arcs via `--aircraft` (or customize `config.json`):

```bash
# Built-in profiles: "Cessna 172S Skyhawk", "Piper PA-28-181 Archer",
#                    "Cirrus SR22", "Beechcraft Baron 58"
python3 main.py --aircraft "Piper PA-28-181 Archer" --fullscreen --fbdev /dev/fb0

# Offline cycling demo (no X-Plane needed)
python3 main.py --demo --cycle-pages --fullscreen

# Probe raw RealSimGear USB serial tokens
sudo systemctl stop garmin-g5.service
python3 main.py --probe-serial
```

Keyboard shortcuts when testing on a desktop monitor:
- `Tab` / `Enter` / `Space` — Toggle or confirm G5 menu
- `Up` / `Down` / `Left` / `Right` — Navigate menu or step active knob (`BARO` / `HDG` / `ALT` / `OBS`)
- `B` / `H` / `A` — Quick-select `BARO`, `HDG`, `ALT` knob mode
- `Esc` / `Q` — Quit

---

## License

MIT License — Copyright (c) 2026 Ron Craighead. See [LICENSE](LICENSE).
