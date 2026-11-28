#!/usr/bin/env python3
"""Standalone Raspberry Pi 3 Garmin G5 display driven directly by X-Plane 12 UDP (AHRS + ADC)."""

from __future__ import annotations

import argparse
import json
import mmap
import os
import time
from pathlib import Path

import pygame

from g5_renderer import G5Renderer, H, W
from remote_control import RemoteControlServer
from rsg_serial import RealSimGearSerial, probe_serial
from xplane_udp import DemoFlightSource, XPlaneUDPClient

CONFIG_PATH = Path(__file__).resolve().parent / "config.json"


def apply_knob_step(source: XPlaneUDPClient | DemoFlightSource, mode: str, direction: int) -> None:
    if direction == 0:
        return
    if mode == "BARO":
        source.send_cmnd("sim/instruments/barometer_up" if direction > 0 else "sim/instruments/barometer_down")
    elif mode == "HDG":
        source.send_cmnd("sim/autopilot/heading_up" if direction > 0 else "sim/autopilot/heading_down")
    elif mode == "ALT":
        source.send_cmnd("sim/autopilot/altitude_up" if direction > 0 else "sim/autopilot/altitude_down")
    elif mode == "OBS":
        source.send_cmnd("sim/radios/obs_HSI_up" if direction > 0 else "sim/radios/obs_HSI_down")


class ScreensaverController:
    """Switches to animated PFD/HSI demo flight after idle disconnect and resumes on live data."""

    def __init__(
        self,
        enabled: bool = True,
        idle_delay_s: float = 4.0,
        page_switch_s: float = 10.0,
        initial_page: str = "pfd",
    ) -> None:
        self.enabled = enabled
        self.idle_delay_s = idle_delay_s
        self.page_switch_s = page_switch_s
        self.active = False
        self.demo_page = initial_page
        self._disconnect_since: float | None = None
        self._last_switch_s = 0.0

    def update(
        self,
        live_connected: bool,
        now_s: float | None = None,
        hold_page: bool = False,
    ) -> tuple[bool, str]:
        now = time.monotonic() if now_s is None else now_s
        if not self.enabled or live_connected:
            self.active = False
            self._disconnect_since = None
            return False, self.demo_page

        if self._disconnect_since is None:
            self._disconnect_since = now

        if not self.active and (now - self._disconnect_since) >= self.idle_delay_s:
            self.active = True
            self._last_switch_s = now

        if (
            self.active
            and not hold_page
            and self.page_switch_s > 0
            and (now - self._last_switch_s) >= self.page_switch_s
        ):
            self.demo_page = "hsi" if self.demo_page == "pfd" else "pfd"
            self._last_switch_s = now

        return self.active, self.demo_page

    def set_manual_page(self, page: str, now_s: float | None = None) -> None:
        self.demo_page = page
        self._last_switch_s = time.monotonic() if now_s is None else now_s


class FramebufferDisplay:
    """Direct Linux framebuffer (/dev/fb0) presenter avoiding KMSDRM EGL 0-alpha black scanout."""

    def __init__(
        self,
        fb_path: str = "/dev/fb0",
        size: tuple[int, int] | None = None,
        bpp: int | None = None,
        stride: int | None = None,
    ) -> None:
        self.fb_path = fb_path
        fb_name = Path(fb_path).name
        sys_dir = Path("/sys/class/graphics") / fb_name

        if size is None:
            try:
                vw, vh = (sys_dir / "virtual_size").read_text(encoding="utf-8").strip().split(",")
                size = (int(vw), int(vh))
            except Exception:
                size = (W, H)
        if bpp is None:
            try:
                bpp = int((sys_dir / "bits_per_pixel").read_text(encoding="utf-8").strip())
            except Exception:
                bpp = 16
        if stride is None:
            try:
                stride = int((sys_dir / "stride").read_text(encoding="utf-8").strip())
            except Exception:
                stride = size[0] * (bpp // 8)

        self.fb_w, self.fb_h = size
        self.bpp = bpp
        self.stride = stride
        self.map_size = self.stride * self.fb_h

        if self.bpp == 16:
            masks = (0xF800, 0x07E0, 0x001F, 0)
        elif self.bpp == 32:
            masks = (0x00FF0000, 0x0000FF00, 0x000000FF, 0)
        else:
            masks = (0x00FF0000, 0x0000FF00, 0x000000FF, 0)

        self.fb_surf = pygame.Surface((self.fb_w, self.fb_h), 0, self.bpp, masks)
        self._fd = os.open(fb_path, os.O_RDWR)
        self._mm: mmap.mmap | None = None
        try:
            self._mm = mmap.mmap(
                self._fd, self.map_size, mmap.MAP_SHARED, mmap.PROT_WRITE | mmap.PROT_READ
            )
        except Exception:
            self._mm = None

        self._tty_hidden = False
        if fb_path == "/dev/fb0":
            try:
                with open("/dev/tty1", "wb") as tty:
                    tty.write(b"\x1b[?25l\x1b[2J\x1b[H")
                    tty.flush()
                self._tty_hidden = True
            except OSError:
                pass

    def present(self, frame: pygame.Surface) -> None:
        if (self.fb_w, self.fb_h) == (W, H):
            self.fb_surf.blit(frame, (0, 0))
        else:
            scale = min(self.fb_w / W, self.fb_h / H)
            sw, sh = int(round(W * scale)), int(round(H * scale))
            ox, oy = (self.fb_w - sw) // 2, (self.fb_h - sh) // 2
            self.fb_surf.fill((0, 0, 0))
            self.fb_surf.blit(pygame.transform.smoothscale(frame, (sw, sh)), (ox, oy))

        pitch = self.fb_surf.get_pitch()
        raw = bytes(self.fb_surf.get_view("0"))
        if self._mm is not None:
            if pitch == self.stride:
                nbytes = min(len(raw), self.map_size)
                self._mm[:nbytes] = raw[:nbytes]
            else:
                row_bytes = min(pitch, self.stride)
                for y in range(self.fb_h):
                    src_off = y * pitch
                    dst_off = y * self.stride
                    self._mm[dst_off : dst_off + row_bytes] = raw[src_off : src_off + row_bytes]
        else:
            if pitch == self.stride:
                os.pwrite(self._fd, raw[: self.map_size], 0)
            else:
                row_bytes = min(pitch, self.stride)
                for y in range(self.fb_h):
                    os.pwrite(self._fd, raw[y * pitch : y * pitch + row_bytes], y * self.stride)

    def close(self) -> None:
        if self._tty_hidden:
            try:
                with open("/dev/tty1", "wb") as tty:
                    tty.write(b"\x1b[?25h")
                    tty.flush()
            except OSError:
                pass
            self._tty_hidden = False
        if self._mm is not None:
            try:
                self._mm.close()
            finally:
                self._mm = None
        if self._fd >= 0:
            try:
                os.close(self._fd)
            finally:
                self._fd = -1


def main() -> int:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    rc_cfg = cfg.get("remote_control", {})
    rsg_cfg = cfg.get("rsg_serial", {})
    ss_cfg = cfg.get("screensaver", {})

    parser = argparse.ArgumentParser(description="Standalone Garmin G5 display for Raspberry Pi 3 + X-Plane 12 UDP")
    parser.add_argument("--host", default=cfg["xplane_host"], help="Windows X-Plane PC IP address")
    parser.add_argument("--port", type=int, default=cfg["xplane_port"], help="X-Plane UDP port (default 49000)")
    parser.add_argument("--fullscreen", action="store_true", default=cfg["display"].get("fullscreen", False))
    parser.add_argument("--width", type=int, default=cfg["display"].get("width", W))
    parser.add_argument("--height", type=int, default=cfg["display"].get("height", H))
    parser.add_argument("--page", choices=["pfd", "hsi"], default=cfg.get("initial_page", "pfd"))
    parser.add_argument("--aircraft", default=None, help="Aircraft profile name from aircraft_profiles.json")
    parser.add_argument("--demo", action="store_true", help="Run with synthetic flight data (no X-Plane needed)")
    parser.add_argument("--demo-state", choices=["cruise", "bank", "vloc", "nodata"], default=None)
    parser.add_argument("--cycle-pages", action="store_true", help="Cycle PFD/HSI periodically when running --demo")
    parser.add_argument("--no-screensaver", action="store_true", help="Show NO X-PLANE DATA instead of screensaver")
    parser.add_argument(
        "--screensaver-interval",
        type=float,
        default=float(ss_cfg.get("page_switch_s", 10.0)),
        help="Seconds between PFD and HSI switches in screensaver/cycle mode (default 10)",
    )
    parser.add_argument("--demo-banner", action="store_true", help="Show amber DEMO badge overlay")
    parser.add_argument("--open-menu", action="store_true", help="Open G5 knob menu on launch (QA/preview)")
    parser.add_argument("--serial-port", default=None, help="RealSimGear G5 USB serial port (default auto)")
    parser.add_argument("--probe-serial", action="store_true", help="Print raw RealSimGear USB serial tokens and exit")
    parser.add_argument("--http-port", type=int, default=int(rc_cfg.get("http_port", 8085)))
    parser.add_argument("--no-remote", action="store_true", help="Disable HTTP/UDP page switcher")
    parser.add_argument("--show-fps", action="store_true", help="Overlay live FPS counter")
    parser.add_argument("--fbdev", default=None, help="Linux framebuffer device path (e.g. /dev/fb0) for console output")
    parser.add_argument("--benchmark", type=int, default=0, help="Render N frames headlessly and print FPS")
    parser.add_argument("--screenshot", default=None, help="Render a single 640x480 frame to PNG and exit")
    args = parser.parse_args()

    if args.probe_serial:
        return probe_serial(args.serial_port, int(rsg_cfg.get("baudrate", 115200)))

    headless = bool(args.screenshot or args.benchmark > 0)
    has_gui = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    fb_path = args.fbdev or (
        "/dev/fb0"
        if (not headless and not has_gui and os.path.exists("/dev/fb0") and os.access("/dev/fb0", os.R_OK | os.W_OK))
        else None
    )
    use_fbdev = bool(fb_path and not headless)

    if headless or use_fbdev:
        os.environ["SDL_VIDEODRIVER"] = "dummy"

    pygame.init()
    if use_fbdev:
        screen = pygame.display.set_mode((W, H))
        fb_display: FramebufferDisplay | None = FramebufferDisplay(fb_path)
    else:
        fb_display = None
        flags = pygame.FULLSCREEN if args.fullscreen and not headless else 0
        screen = pygame.display.set_mode((args.width, args.height), flags)
        pygame.display.set_caption("Garmin G5 — X-Plane 12")
        if cfg["display"].get("hide_cursor", True) and not headless:
            pygame.mouse.set_visible(False)

    use_demo_cli = bool(args.demo or args.demo_state or args.benchmark > 0)
    page_dref = rc_cfg.get("xplane_page_dref")
    source: XPlaneUDPClient | DemoFlightSource = (
        DemoFlightSource(preset=args.demo_state)
        if use_demo_cli
        else XPlaneUDPClient(
            host=args.host,
            port=args.port,
            rate_hz=int(cfg.get("rate_hz", 30)),
            rx_timeout_s=float(cfg.get("rx_timeout_s", 2.5)),
            page_dref=page_dref,
        )
    )
    source.start()
    demo_source = source if isinstance(source, DemoFlightSource) else DemoFlightSource()

    serial_active = bool(args.serial_port or rsg_cfg.get("enabled", True))
    rsg = RealSimGearSerial(rsg_cfg, port_override=args.serial_port)
    if serial_active and not headless:
        rsg.start()

    live_page = args.page
    displayed_page = live_page
    screensaver = ScreensaverController(
        enabled=bool(ss_cfg.get("enabled", True) and not args.no_screensaver and not use_demo_cli),
        idle_delay_s=float(ss_cfg.get("idle_delay_s", 4.0)),
        page_switch_s=args.screensaver_interval,
        initial_page=live_page,
    )

    remote: RemoteControlServer | None = None
    if rc_cfg.get("enabled", True) and not args.no_remote and not headless:
        remote = RemoteControlServer(
            http_port=args.http_port,
            udp_port=int(rc_cfg.get("udp_port", 49005)),
            get_page=lambda: displayed_page,
        )
        remote.start()

    vspeeds = cfg["vspeeds"]
    profiles_path = Path(__file__).resolve().parent / "aircraft_profiles.json"
    if args.aircraft and profiles_path.exists():
        profiles = json.loads(profiles_path.read_text(encoding="utf-8"))
        if args.aircraft in profiles:
            vspeeds = profiles[args.aircraft]

    renderer = G5Renderer(
        vspeeds,
        show_knob_badge=bool(cfg.get("show_knob_badge", True) or serial_active),
    )
    clock = pygame.time.Clock()
    target_fps = int(cfg["display"].get("fps", 30))
    last_page_dref: float | None = None
    active_source: XPlaneUDPClient | DemoFlightSource = source
    last_cycle_s = time.monotonic()

    try:
        if args.benchmark > 0:
            t0 = time.perf_counter()
            for i in range(args.benchmark):
                renderer.draw(source.snapshot(), page="hsi" if (i % 2) else "pfd")
            dt = time.perf_counter() - t0
            avg_ms = (dt / args.benchmark) * 1000.0
            fps = args.benchmark / dt if dt > 0 else 0.0
            print(f"Benchmark ({args.benchmark} frames): {avg_ms:.2f} ms/frame ({fps:.1f} FPS)")
            return 0

        if args.screenshot:
            if args.open_menu:
                renderer.open_menu(live_page)
            frame = renderer.draw(source.snapshot(), page=live_page, demo_banner=args.demo_banner)
            pygame.image.save(frame, args.screenshot)
            print(f"Saved screenshot -> {args.screenshot}")
            return 0

        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key in (pygame.K_ESCAPE, pygame.K_q):
                        running = False
                    elif event.key == pygame.K_TAB:
                        new_page = "hsi" if displayed_page == "pfd" else "pfd"
                        live_page = new_page
                        displayed_page = new_page
                        screensaver.set_manual_page(new_page)
                        last_cycle_s = time.monotonic()
                        renderer.menu_open = False
                    elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                        if not renderer.menu_open:
                            renderer.open_menu(displayed_page)
                        else:
                            new_page = renderer.confirm_menu(displayed_page)
                            if new_page != displayed_page:
                                live_page = new_page
                                displayed_page = new_page
                                screensaver.set_manual_page(new_page)
                                last_cycle_s = time.monotonic()
                    elif event.key == pygame.K_b:
                        renderer.knob_idx = renderer.knob_modes.index("BARO")
                        renderer.menu_open = False
                    elif event.key == pygame.K_h:
                        renderer.knob_idx = renderer.knob_modes.index("HDG")
                        renderer.menu_open = False
                    elif event.key == pygame.K_a:
                        renderer.knob_idx = renderer.knob_modes.index("ALT")
                        renderer.menu_open = False
                    elif event.key in (pygame.K_RIGHT, pygame.K_UP):
                        if renderer.menu_open:
                            renderer.step_menu(+1)
                        else:
                            apply_knob_step(active_source, renderer.active_knob_mode(), +1)
                    elif event.key in (pygame.K_LEFT, pygame.K_DOWN):
                        if renderer.menu_open:
                            renderer.step_menu(-1)
                        else:
                            apply_knob_step(active_source, renderer.active_knob_mode(), -1)

            if serial_active:
                for evt in rsg.poll_events():
                    if evt == "PRESS":
                        if not renderer.menu_open:
                            renderer.open_menu(displayed_page)
                        else:
                            new_page = renderer.confirm_menu(displayed_page)
                            if new_page != displayed_page:
                                live_page = new_page
                                displayed_page = new_page
                                screensaver.set_manual_page(new_page)
                                last_cycle_s = time.monotonic()
                    elif evt == "POWER":
                        new_page = "hsi" if displayed_page == "pfd" else "pfd"
                        live_page = new_page
                        displayed_page = new_page
                        screensaver.set_manual_page(new_page)
                        last_cycle_s = time.monotonic()
                        renderer.menu_open = False
                    elif evt == "CW":
                        if renderer.menu_open:
                            renderer.step_menu(+1)
                        else:
                            apply_knob_step(active_source, renderer.active_knob_mode(), +1)
                    elif evt == "CCW":
                        if renderer.menu_open:
                            renderer.step_menu(-1)
                        else:
                            apply_knob_step(active_source, renderer.active_knob_mode(), -1)

            if remote is not None:
                for cmd in remote.poll_commands():
                    if cmd in ("pfd", "hsi", "toggle"):
                        new_page = (
                            "hsi" if displayed_page == "pfd" else "pfd"
                        ) if cmd == "toggle" else cmd
                        live_page = new_page
                        displayed_page = new_page
                        screensaver.set_manual_page(new_page)
                        last_cycle_s = time.monotonic()

            now = time.monotonic()
            live_state = source.snapshot()
            if use_demo_cli:
                active_source = source
                state = live_state
                if (
                    args.cycle_pages
                    and not renderer.menu_open
                    and args.screensaver_interval > 0
                    and (now - last_cycle_s) >= args.screensaver_interval
                ):
                    displayed_page = "hsi" if displayed_page == "pfd" else "pfd"
                    last_cycle_s = now
                show_demo = bool(args.demo_banner or args.cycle_pages)
            else:
                in_screensaver, ss_page = screensaver.update(
                    live_state.connected,
                    now_s=now,
                    hold_page=renderer.menu_open,
                )
                if in_screensaver:
                    active_source = demo_source
                    state = demo_source.snapshot(now_s=now)
                    displayed_page = ss_page
                    show_demo = bool(ss_cfg.get("show_banner", True) or args.demo_banner)
                else:
                    active_source = source
                    state = live_state
                    if state.page_dref_val is not None:
                        cur_bool = state.page_dref_val >= 0.5
                        if last_page_dref is None or (last_page_dref >= 0.5) != cur_bool:
                            live_page = "hsi" if cur_bool else "pfd"
                        last_page_dref = state.page_dref_val
                    displayed_page = live_page
                    show_demo = bool(args.demo_banner)

            fps_val = clock.get_fps() if args.show_fps else None
            frame = renderer.draw(state, page=displayed_page, fps=fps_val, demo_banner=show_demo)
            if fb_display is not None:
                fb_display.present(frame)
            else:
                if (args.width, args.height) == (W, H):
                    screen.blit(frame, (0, 0))
                else:
                    scale = min(args.width / W, args.height / H)
                    sw, sh = int(round(W * scale)), int(round(H * scale))
                    ox, oy = (args.width - sw) // 2, (args.height - sh) // 2
                    screen.fill((0, 0, 0))
                    screen.blit(pygame.transform.smoothscale(frame, (sw, sh)), (ox, oy))

                pygame.display.flip()
            clock.tick(target_fps)
    finally:
        if fb_display is not None:
            fb_display.close()
        if remote is not None:
            remote.stop()
        if serial_active:
            rsg.stop()
        source.stop()
        pygame.quit()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
