# X-Plane.org Downloads Submission Copy

Use the sections below when posting **Pi-Garmin-G5** to the **X-Plane.org Downloads -> Utilities** section.

---

## Title
**Pi-Garmin-G5 — Standalone Raspberry Pi 3 Garmin G5 (PFD & HSI) for X-Plane 12**

## Category
`Utilities` (or `Cockpit Builders / Hardware Utilities`)

## Requirements
- X-Plane 12
- Raspberry Pi 3 (or 4/5/Zero 2 W running Raspberry Pi OS Lite / Desktop), OR any Linux/macOS/Windows Python 3 + Pygame host
- Optional: **RealSimGear G5** bezel (tested directly on HDMI + USB `/dev/ttyACM0`), or any `640×480` display

---

## Short Summary / Tagline
Drive a dedicated **RealSimGear G5** (or any 640×480 display) straight from a **$35 Raspberry Pi 3** over native X-Plane 12 UDP — **zero plugins**, **zero extra GPU ports**, and **zero Air Manager licenses** required.

---

## Full Description (Copy & Paste)

**Pi-Garmin-G5** turns a standalone **Raspberry Pi 3** and a **RealSimGear G5** (or any small HDMI screen) into a crisp, authentic **Garmin G5 PFD & HSI** connected over your home Wi-Fi or Ethernet to **X-Plane 12**.

### Why Build This?
Many home cockpit builders run out of GPU DisplayPorts or don't want Air Manager / heavy X-Plane plugins just to drive one secondary glass gauge. Because **X-Plane 12** natively broadcasts any dataref over UDP (`RREF` port `49000`) and accepts native commands (`CMND`), a single lightweight Python + Pygame app on a Pi 3 renders full **640×480** Garmin G5 symbology straight to the Linux framebuffer (`/dev/fb0`) at **~25 FPS** (`40.46 ms/frame`)!

### Key Features
- **Zero X-Plane Plugins Needed:** Connects directly to X-Plane 12's native UDP (`40` verified AHRS, ADC, GPS/VLOC, Autopilot, Wind, and Electrical datarefs).
- **Direct RealSimGear G5 USB Hardware Support:** Plug both the G5 HDMI and USB cables directly into your Pi 3!
  - **Press Rotary Knob:** Opens the **8-button G5 Menu** (`PFD | HSI | BARO | HDG | ALT | OBS | B1 | B2`), pre-selecting the other page for a quick double-press toggle.
  - **Power Button:** Instant **PFD ↔ HSI** flip.
  - **Turn Knob:** Adjusts `BARO`, `HDG`, `ALT`, or `OBS` live in X-Plane 12.
- **Authentic Garmin G5 PFD & HSI Symbology:**
  - High-legibility `16–38 px` bold typography tuned for a `3.5"` panel.
  - Full-bleed horizon behind translucent airspeed, altitude, heading, and autopilot tapes.
  - Rolling drum IAS & Garmin step-cutout altimeter + **6-second Magenta Airspeed Trend Vector** + POH V-speed arcs (`C172S`, `PA-28`, `SR22`, `Baron 58` included).
  - Top Heading/Track tape with **Magenta Ground Track Diamond**, turn-rate bar, AP Scoreboard (`AP`/`FD`/`HDG`/`NAV`/`ALT`/`VS`/`GS`), Flight Director V-bar, and lower-center white slip/skid ball.
  - HSI with automatic **Magenta (`GPS`)** / **Green (`VLOC1`/`VLOC2`)** switching, `DIST` NM box, Wind Vector arrow, Dashed Ground Track line, White Bearing Separation Ring, and toggleable Cyan **Bearing Pointers 1 & 2**.
- **Boots Straight Into Instrument Mode:** Includes systemd unit (`garmin-g5.service`) targeting console `/dev/fb0` on Raspberry Pi OS Lite.
- **Automatic 10-Second Demo Screensaver:** When X-Plane isn't running, plays a smooth synthetic Cessna 172S flight (climbs, turns, cruise, descents) cycling **PFD ↔ HSI every 10 seconds**, and snaps immediately to live data when you load a flight.
- **Bonus Web/UDP Page Switcher:** Built-in HTTP (`http://g5-display.local:8085/`) and UDP (`49005`) remote switcher.

### Quick Install on Raspberry Pi 3
```bash
git clone https://github.com/rpcraighead/pi-garmin-g5.git ~/pi-garmin-g5
cd ~/pi-garmin-g5
# Edit xplane_host in config.json to your X-Plane PC's IP
chmod +x install_pi3.sh && ./install_pi3.sh
```

### Source Code & Documentation
- **GitHub (MIT License):** https://github.com/rpcraighead/pi-garmin-g5

---

## Screenshots to Attach on X-Plane.org
Upload the 4 PNGs from `docs/`:
1. `docs/g5_pfd_climb.png` — *Garmin G5 PFD showing full-bleed horizon, translucent rolling-drum tapes, AP/FD scoreboard, 6-sec trend vector, and ground track diamond.*
2. `docs/g5_hsi_gps.png` — *Garmin G5 HSI in GPS mode (magenta) with wind vector, dashed track line, and Cyan Bearing Pointer 1.*
3. `docs/g5_hsi_vloc.png` — *Garmin G5 HSI in VLOC1 mode (green) with localizer/glideslope deviation and DME distance.*
4. `docs/g5_knob_menu.png` — *RealSimGear G5 rotary knob 8-item menu (`PFD`, `HSI`, `BARO`, `HDG`, `ALT`, `OBS`, `B1`, `B2`) + Screensaver `DEMO` mode.*
