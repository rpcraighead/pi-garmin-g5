"""Direct-connect Garmin G5 display for X-Plane on Windows and desktop Linux."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import pygame

from g5_controls import apply_knob_step
from g5_renderer import G5Renderer, H, W
from rsg_serial import RealSimGearSerial
from xplane_udp import DemoFlightSource, XPlaneUDPClient

ASSETS = Path(__file__).resolve().parent
TITLE = "G5 Desktop | X-Plane 12"
NATIVE = (W, H)


def settings_path():
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return root / "G5Desktop" / "settings.json"


def read_settings(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (ValueError, OSError):
        return {}


def write_settings(path, data):
    tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            json.dump(data, f, indent=2)
        tmp.replace(path)
        return True
    except OSError:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        return False


def choose_display(sizes, saved, override, force_window=False):
    """Auto-fill a clearly distinguishable external bezel, not the main screen."""
    if not sizes:
        raise RuntimeError("No display detected.")
    if override is not None:
        if not 0 <= override < len(sizes):
            raise ValueError(f"Display {override} unavailable. Choose 0 to {len(sizes)-1}.")
        return override, not force_window
    matches = [i for i, size in enumerate(sizes) if i > 0 and size == NATIVE]
    # Prefer a uniquely identifiable panel when displays are reordered.
    idx = saved.get("display")
    saved_size = saved.get("size")
    is_valid = type(idx) is int and 0 <= idx < len(sizes) and saved_size == list(sizes[idx])
    if is_valid and saved_size == list(NATIVE) and len(matches) == 1:
        idx = matches[0]
    if is_valid:
        return idx, bool(saved.get("fullscreen")) and not force_window
    if len(matches) == 1:
        return matches[0], not force_window
    return 0, False


def serial_ports():
    try:
        from serial.tools import list_ports
        return list(list_ports.comports())
    except (ImportError, OSError):
        return []


def port_identity(port):
    return [getattr(port, name, None) for name in ("vid", "pid", "serial_number")]


def session_port_identity(port):
    return tuple(getattr(port, field, None) for field in
                 ("device", "vid", "pid", "serial_number", "location", "hwid"))


def looks_like_g5(port):
    label = " ".join(str(getattr(port, key, "") or "") for key in
                     ("manufacturer", "product", "description", "interface"))
    return bool(re.search(r"real\s*sim\s*gear", label, re.I) and re.search(r"\bG5(?:\b|V\d)", label, re.I))


def select_port(ports, selected=None, mode="auto"):
    """Do not open any unidentified serial device automatically."""
    if mode == "off":
        return None
    if mode == "selected":
        if not isinstance(selected, dict):
            return None
        ident = selected.get("usb")
        if isinstance(ident, list) and len(ident) == 3 and all(x is not None for x in ident):
            identified = [p for p in ports if port_identity(p) == ident]
            if len(identified) == 1:
                return identified[0].device
        # Non-unique hardware identities are confirmed per run; do not silently
        # reopen a generic COM number that the OS may have recycled.
        return None
    matches = [p.device for p in ports if looks_like_g5(p)]
    return matches[0] if len(matches) == 1 else None


def make_screen(sizes, index, fullscreen, reset=False):
    if reset:
        # Recreate the SDL window to apply the target display reliably.
        pygame.display.quit()
        pygame.display.init()
    dw, dh = sizes[index]
    size = (dw, dh) if fullscreen else (min(dw, W), min(dh, H))
    flags = pygame.FULLSCREEN if fullscreen else pygame.RESIZABLE
    try:
        screen = pygame.display.set_mode(size, flags, display=index)
    except pygame.error:
        if not fullscreen:
            raise
        screen = pygame.display.set_mode((W, H), pygame.RESIZABLE, display=index)
        fullscreen = False
    pygame.mouse.set_visible(not fullscreen)
    pygame.display.set_caption(TITLE)
    return screen, fullscreen


def fit(screen, frame):
    sw, sh = screen.get_size()
    ratio = min(sw / W, sh / H)
    dims = max(1, round(W * ratio)), max(1, round(H * ratio))
    screen.fill((0, 0, 0))
    if dims != NATIVE:
        frame = pygame.transform.smoothscale(frame, dims)
    screen.blit(frame, frame.get_rect(center=(sw // 2, sh // 2)))


class SetupMenu:
    def __init__(self, entries):
        self.entries = entries
        self.index = 0

    def step(self, amount):
        self.index = (self.index + amount) % len(self.entries)

    def draw(self, frame, font, serial_status):
        box = pygame.Rect(32, 66, W - 64, H - 132)
        frame.fill((14, 20, 29), box)
        pygame.draw.rect(frame, (95, 125, 143), box, 2)

        def label(text, y, color=(235, 243, 249)):
            # SDL font fallback varies across machines; cap the width.
            surf = font.render(text[:100], True, color)
            if surf.get_width() > box.width - 24:
                surf = pygame.transform.smoothscale(surf, (box.width - 24, surf.get_height()))
            frame.blit(surf, (46, y))

        label("G5 USB controls | select the actual bezel", 80, (95, 218, 255))
        label(serial_status, 108)
        top = min(max(0, self.index - 5), max(0, len(self.entries) - 6))
        for row, (name, _) in enumerate(self.entries[top:top + 6]):
            y = 147 + 31 * row
            selected = row + top == self.index
            if selected:
                frame.fill((43, 71, 88), (42, y - 4, box.width - 20, 27))
            label(name, y)
        label("Up/Down: choose   Enter: apply   Esc: cancel", 346)


def main(argv=None):
    parser = argparse.ArgumentParser(description="G5 desktop display for local X-Plane 12")
    parser.add_argument("--port", type=int, default=49000, help="X-Plane native UDP port")
    parser.add_argument("--display", type=int, help="Zero-based OS display index")
    parser.add_argument("--windowed", action="store_true")
    parser.add_argument("--serial-port", help="Exact G5 USB port, e.g. COM4 or /dev/ttyACM0")
    parser.add_argument("--no-serial", action="store_true")
    parser.add_argument("--aircraft", help="Aircraft profile name")
    parser.add_argument("--demo", action="store_true", help="Explicit demo; never sends commands to the sim")
    parser.add_argument("--page", choices=["pfd", "hsi"])
    parser.add_argument("--frames", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--screenshot", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--settings", type=Path, default=settings_path(), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535 or args.frames < 0:
        parser.error("Invalid UDP port or frame count.")

    path = args.settings
    prefs = read_settings(path)
    profiles = json.loads((ASSETS / "aircraft_profiles.json").read_text(encoding="utf-8"))
    base = json.loads((ASSETS / "config.json").read_text(encoding="utf-8"))
    default_profile = base["aircraft_profile"]
    profile = args.aircraft or prefs.get("profile")
    if args.aircraft and args.aircraft not in profiles:
        parser.error("Aircraft profile not found. Available: " + ", ".join(profiles))
    if not isinstance(profile, str) or profile not in profiles:
        profile = default_profile
    page = args.page or prefs.get("page")
    if page not in ("pfd", "hsi"):
        page = "pfd"
    serial_mode = prefs.get("serial_mode", "auto")
    if serial_mode not in ("auto", "off", "selected"):
        serial_mode = "auto"
    selected_port = prefs.get("serial_selected")
    transient_port = None
    override_port = args.serial_port
    if override_port:
        serial_mode = "auto"
    serial_cfg = dict(base["rsg_serial"], strict_tokens=True)
    rsg = None
    menu = None
    warning = ""
    source = None

    # Avoid starting or taking over any audio device.
    pygame.display.init()
    pygame.font.init()
    try:
        sizes = pygame.display.get_desktop_sizes()
        try:
            index, fullscreen = choose_display(sizes, prefs, args.display, args.windowed)
        except ValueError as exc:
            parser.error(str(exc))
        screen, fullscreen = make_screen(sizes, index, fullscreen)
        font = pygame.font.Font(None, 22)
        renderer = G5Renderer(profiles[profile], show_knob_badge=True)
        source = DemoFlightSource() if args.demo else XPlaneUDPClient(
            "127.0.0.1", port=args.port, local_only=True
        )
        source.start()
        clock = pygame.time.Clock()

        def save():
            nonlocal warning
            if not write_settings(path, prefs):
                warning = "Could not save preferences."

        def remember_display():
            prefs.update(display=index, size=list(sizes[index]), fullscreen=fullscreen)
            save()

        def discover(_configured):
            if override_port:
                return override_port
            ports = serial_ports()
            stable = select_port(ports, selected_port, serial_mode)
            if stable is not None:
                return stable
            if transient_port is not None:
                candidates = [p for p in ports if session_port_identity(p) == transient_port]
                if len(candidates) == 1:
                    return candidates[0].device
            return None

        def start_serial():
            if args.no_serial or serial_mode == "off":
                return None
            worker = RealSimGearSerial(serial_cfg, discover=discover, strict_tokens=True)
            worker.start()
            return worker

        def usb_status():
            if rsg and rsg.active_port:
                return f"USB: {rsg.active_port}"
            if rsg and rsg.last_error:
                return f"USB unavailable: {rsg.last_error}"
            if args.no_serial or serial_mode == "off":
                return "USB off"
            return "USB not found | F2 to choose a port"

        def action(evt, connected):
            nonlocal page
            old_page = page
            if evt == "POWER":
                page = "hsi" if page == "pfd" else "pfd"
                renderer.menu_open = False
            elif evt == "PRESS":
                if renderer.menu_open:
                    page = renderer.confirm_menu(page)
                else:
                    renderer.open_menu(page)
            elif evt in ("CW", "CCW"):
                step = 1 if evt == "CW" else -1
                if renderer.menu_open:
                    renderer.step_menu(step)
                elif connected and not args.demo:
                    apply_knob_step(source, renderer.active_knob_mode(), step)
            if page != old_page:
                prefs["page"] = page
                save()

        rsg = start_serial()
        frame_count = 0
        running = True
        last_caption = ""
        while running:
            connected = source.snapshot().connected
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                    break
                if event.type != pygame.KEYDOWN:
                    continue
                key = event.key
                if menu is not None:
                    if key == pygame.K_ESCAPE:
                        menu = None
                    elif key in (pygame.K_UP, pygame.K_LEFT):
                        menu.step(-1)
                    elif key in (pygame.K_DOWN, pygame.K_RIGHT):
                        menu.step(1)
                    elif key in (pygame.K_RETURN, pygame.K_SPACE):
                        _, selected = menu.entries[menu.index]
                        if rsg:
                            rsg.stop()
                        transient_port = None
                        override_port = None
                        selected_port = None
                        if isinstance(selected, str):
                            serial_mode = selected
                        else:
                            serial_mode = "selected"
                            selected_port = {"usb": port_identity(selected)}
                            transient_port = session_port_identity(selected)
                        prefs.update(serial_mode=serial_mode, serial_selected=selected_port)
                        save()
                        rsg = start_serial()
                        menu = None
                    continue
                if key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False
                    break
                if key == pygame.K_F2 and not args.no_serial:
                    entries = [("Automatic: recognized RealSimGear G5 only", "auto"), ("Disable USB", "off")]
                    entries.extend((f"{p.device} | {p.description}", p) for p in serial_ports())
                    menu = SetupMenu(entries)
                elif key == pygame.K_F3:
                    names = list(profiles)
                    profile = names[(names.index(profile) + 1) % len(names)]
                    old = renderer
                    renderer = G5Renderer(profiles[profile], show_knob_badge=True)
                    renderer.knob_idx, renderer.brg1_mode, renderer.brg2_mode = old.knob_idx, old.brg1_mode, old.brg2_mode
                    prefs["profile"] = profile
                    save()
                elif key in (pygame.K_F10, pygame.K_F11):
                    sizes = pygame.display.get_desktop_sizes()
                    if key == pygame.K_F10:
                        index = (index + 1) % len(sizes)
                    else:
                        index = min(index, len(sizes) - 1)
                        fullscreen = not fullscreen
                    screen, fullscreen = make_screen(sizes, index, fullscreen, reset=True)
                    last_caption = ""
                    remember_display()
                elif key == pygame.K_TAB:
                    action("POWER", connected)
                elif key in (pygame.K_RETURN, pygame.K_SPACE):
                    action("PRESS", connected)
                elif key in (pygame.K_UP, pygame.K_RIGHT):
                    action("CW", connected)
                elif key in (pygame.K_DOWN, pygame.K_LEFT):
                    action("CCW", connected)
            if not running:
                break
            if rsg:
                serial_events = rsg.poll_events()
                if menu is None:
                    for evt in serial_events:
                        action(evt, connected)
            state = source.snapshot()
            status = "DEMO" if args.demo else "LIVE" if state.connected else f"Waiting for X-Plane UDP {args.port}"
            caption = f"{TITLE} | {status} | {profile} | {usb_status()} | F2 USB, F3 aircraft, F10 screen, F11 full"
            if caption != last_caption:
                pygame.display.set_caption(caption)
                last_caption = caption
            frame = renderer.draw(state, page=page, demo_banner=args.demo)
            if menu:
                menu.draw(frame, font, usb_status())
            elif warning:
                frame.blit(font.render(warning, True, (255, 190, 75)), (8, H - 23))
            fit(pygame.display.get_surface() or screen, frame)
            pygame.display.flip()
            frame_count += 1
            if args.frames and frame_count >= args.frames:
                if args.screenshot:
                    pygame.image.save(frame, args.screenshot)
                break
            clock.tick(30)
    finally:
        if rsg:
            rsg.stop()
        if source:
            source.stop()
        pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
