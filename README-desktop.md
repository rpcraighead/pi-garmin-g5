# G5 Desktop for X-Plane 12

A PC version of the Pi Garmin G5 display. Use on Windows or desktop Linux with X-Plane on the **same** PC. No Raspberry Pi, separate X-Plane plug-in, network address configuration, or Air Manager needed. Flight simulation only; not a Garmin or RealSimGear product or approved avionics.

1. Connect the RealSimGear bezel’s HDMI and USB to this PC. In the OS display settings, extend the desktop to the bezel rather than mirroring. Use 640×480 if the bezel supports it.
2. Load a flight in X-Plane 12. Open **G5Desktop** on Linux or **G5Desktop.exe** on Windows. It connects to X-Plane’s native UDP listener on `127.0.0.1:49000`. Leave that port at its default or launch with `--port PORT`.
3. A single secondary 640×480 monitor is picked automatically. Otherwise the app opens windowed. Press **F10** to choose a different screen and **F11** to toggle fullscreen. It preserves 4:3 proportions and remembers your selection.
4. If the USB knob does not respond, press **F2** and select the bezel’s serial port, not an unrelated COM/USB device. Auto mode opens only a single port explicitly identified as RealSimGear G5. Certain firmware or OS drivers give it a generic label; identify the port by checking which appears when the bezel is connected. Unique USB identities are remembered; generic devices without a unique identity may need to be picked again. If the RealSimGear plug-in or another app already owns the port, release that port first. On Linux, use the normal serial-device permissions for your distro, not root. Windows may need the vendor’s USB driver if the bezel does not appear as a COM port.

**Knob:** Press for the instrument menu, rotate to select/adjust, or use the power button for PFD↔HSI. Keyboard: Tab switches pages, Enter opens/confirms the menu, arrow keys turn the knob, and Esc quits. **F3** cycles and remembers the aircraft-speed profile (default C172S; check that it matches your aircraft). The profile is identified in the window title. This version supports one G5 display instance per PC; it does not automatically identify aircraft or claim support for custom avionics/datarefs.

The app displays **NO X-PLANE DATA** on lost or unavailable telemetry and reconnects automatically. It does not silently substitute demo data or send knob commands when the required telemetry is stale. Try `G5Desktop --demo` in a terminal to see a labeled demonstration without X-Plane. No inbound LAN services are opened.

## Build or run from source

Python 3.12+ and the dependencies below. Build on the platform where you will run the executable; a Linux build does not generate a Windows binary.

**Linux**
```bash
python3 -m venv .venv-desktop
.venv-desktop/bin/python -m pip install -r requirements-desktop-build.txt
.venv-desktop/bin/python scripts/build_desktop.py
./dist/G5Desktop
```

**Windows PowerShell**
```powershell
py -3.12 -m venv .venv-desktop
.venv-desktop\Scripts\python.exe -m pip install -r requirements-desktop-build.txt
.venv-desktop\Scripts\python.exe scripts\build_desktop.py
.\dist\G5Desktop.exe
```

To run unfrozen, use the same environment to launch `pc_app.py` instead. Build and hardware verification are separate: check the native display placement, USB controls, and X-Plane telemetry on the actual target PC before distributing the app.
