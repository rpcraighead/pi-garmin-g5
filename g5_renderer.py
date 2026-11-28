"""Garmin G5 (PFD Attitude & HSI) high-legibility Pygame renderer for 640x480 Pi 3 cockpit panels."""

from __future__ import annotations

import math
from typing import Any

import pygame

from xplane_udp import G5State

W, H = 640, 480
CX, CY = 308, 250  # PFD center between 112 px airspeed column and 136 px alt/VSI column

# Garmin G5 colors
BLACK = (0, 0, 0)
DARK_PANEL = (16, 20, 28)
TAPE_BG = (14, 18, 26)
SKY_BLUE = (18, 108, 210)
GROUND_BROWN = (118, 70, 28)
WHITE = (248, 250, 252)
LIGHT_GRAY = (195, 204, 216)
DIM_GRAY = (96, 108, 124)
YELLOW = (255, 214, 0)
CYAN = (0, 226, 255)
MAGENTA = (242, 68, 236)
GREEN = (42, 224, 82)
RED = (232, 38, 38)
AMBER = (255, 168, 0)


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def _norm_deg(deg: float) -> float:
    d = deg % 360.0
    return 360.0 if d == 0.0 else d


def _angle_diff(target: float, current: float) -> float:
    return (target - current + 180.0) % 360.0 - 180.0


class G5Renderer:
    """Renders high-legibility Garmin G5 PFD and HSI onto a native 640x480 surface."""

    def __init__(self, vspeeds: dict[str, Any], show_knob_badge: bool = False) -> None:
        self.vspeeds = vspeeds
        self.show_knob_badge = show_knob_badge
        self.canvas = pygame.Surface((W, H))
        self.att_surf = pygame.Surface((W, H))

        # High-legibility bold typography tuned for a 3.5-inch 640x480 cockpit panel (min 16 px)
        self.f_xs = pygame.font.SysFont("dejavusans,arial,sans", 16, bold=True)
        self.f_sm = pygame.font.SysFont("dejavusans,arial,sans", 20, bold=True)
        self.f_md = pygame.font.SysFont("dejavusans,arial,sans", 24, bold=True)
        self.f_lg = pygame.font.SysFont("dejavusans,arial,sans", 30, bold=True)
        self.f_xl = pygame.font.SysFont("dejavusans,arial,sans", 36, bold=True)

        self.knob_modes = ["BARO", "HDG", "ALT", "OBS"]
        self.knob_idx = 0
        self.menu_items = ["PFD", "HSI", "BARO", "HDG", "ALT", "OBS", "BRG1", "BRG2"]
        self.menu_idx = 0
        self.menu_open = False
        self.brg1_mode = "NAV1"
        self.brg2_mode = "OFF"

        # Pre-allocated translucent overlays (created once so Pi 3 hits high FPS)
        self._ov_ias = pygame.Surface((112, 398), pygame.SRCALPHA)
        self._ov_ias.fill((10, 14, 22, 178))
        self._ov_alt = pygame.Surface((114, 398), pygame.SRCALPHA)
        self._ov_alt.fill((10, 14, 22, 178))
        self._ov_hdg = pygame.Surface((392, 54), pygame.SRCALPHA)
        self._ov_hdg.fill((10, 14, 22, 184))
        self._ov_ap = pygame.Surface((392, 26), pygame.SRCALPHA)
        self._ov_ap.fill((6, 8, 14, 218))
        self._ov_bot = pygame.Surface((392, 34), pygame.SRCALPHA)
        self._ov_bot.fill((6, 8, 14, 198))
        self._ov_slip = pygame.Surface((144, 26), pygame.SRCALPHA)
        self._ov_slip.fill((10, 14, 22, 195))

        # Pre-allocated rolling digit drum windows
        self._ias_ones_surf = pygame.Surface((26, 46))
        self._ias_tens_surf = pygame.Surface((54, 46))
        self._alt_hund_surf = pygame.Surface((58, 40))
        self._alt_tens_surf = pygame.Surface((34, 52))

        # Pre-rendered glyph caches
        self._pitch_lbls = {d: self.f_sm.render(str(d), True, WHITE) for d in (10, 20, 30)}
        self._ias_lbls = {k: self.f_md.render(str(k), True, WHITE) for k in range(0, 260, 10)}
        self._ias_digits = {d: self.f_xl.render(str(d), True, WHITE) for d in range(10)}
        self._alt20_lbls = {d: self.f_sm.render(f"{d:02d}", True, WHITE) for d in (0, 20, 40, 60, 80)}

        self._hdg_lbls: dict[int, pygame.Surface] = {}
        self._hsi_lbls: dict[int, pygame.Surface] = {}
        lbl_map = {0: "N", 90: "E", 180: "S", 270: "W"}
        for d in range(0, 360, 30):
            s_lbl = lbl_map.get(d, str(d // 10))
            col = YELLOW if d in (0, 90, 180, 270) else WHITE
            self._hdg_lbls[d] = self.f_md.render(s_lbl, True, col)
            self._hsi_lbls[d] = self.f_lg.render(s_lbl, True, col)

        self._vbug_surfs = [
            (float(b["speed"]), tuple(b["color"]), self.f_xs.render(b["label"], True, tuple(b["color"])))
            for b in vspeeds.get("bugs", [])
        ]
        self._lbl_tas = self.f_xs.render("TAS", True, LIGHT_GRAY)
        self._lbl_gs = self.f_xs.render("GS", True, LIGHT_GRAY)
        self._lbl_alt = self.f_xs.render("ALT", True, LIGHT_GRAY)
        self._lbl_hdg = self.f_xs.render("HDG", True, LIGHT_GRAY)
        self._lbl_crs = self.f_xs.render("CRS", True, LIGHT_GRAY)
        self._lbl_wind = self.f_xs.render("WIND", True, LIGHT_GRAY)
        self._lbl_dist = self.f_xs.render("DIST", True, LIGHT_GRAY)
        self._lbl_no_data = self.f_lg.render("NO X-PLANE DATA", True, RED)
        self._lbl_demo = self.f_xs.render("DEMO", True, AMBER)
        self._lbl_menu_hdr = self.f_xs.render(
            "G5 MENU  (TURN TO SELECT, PRESS TO SET)", True, LIGHT_GRAY
        )

    def active_knob_mode(self) -> str:
        return self.knob_modes[self.knob_idx]

    def open_menu(self, current_page: str) -> None:
        self.menu_open = True
        self.menu_idx = 1 if current_page == "pfd" else 0

    def step_menu(self, delta: int) -> None:
        self.menu_idx = (self.menu_idx + delta) % len(self.menu_items)

    def confirm_menu(self, current_page: str) -> str:
        self.menu_open = False
        choice = self.menu_items[self.menu_idx]
        if choice == "PFD":
            return "pfd"
        if choice == "HSI":
            return "hsi"
        if choice == "BRG1":
            cycle = ("OFF", "NAV1", "GPS")
            self.brg1_mode = cycle[(cycle.index(self.brg1_mode) + 1) % len(cycle)]
            return current_page
        if choice == "BRG2":
            cycle = ("OFF", "NAV2", "GPS")
            self.brg2_mode = cycle[(cycle.index(self.brg2_mode) + 1) % len(cycle)]
            return current_page
        self.knob_idx = self.knob_modes.index(choice)
        return current_page

    def draw(
        self,
        state: G5State,
        page: str = "pfd",
        fps: float | None = None,
        demo_banner: bool = False,
    ) -> pygame.Surface:
        if page == "hsi":
            self._draw_hsi(state, demo_banner=demo_banner)
        else:
            self._draw_pfd(state, demo_banner=demo_banner)

        if not state.connected:
            self._draw_no_data_overlay(page)

        if self.menu_open:
            self._draw_menu_overlay(page)

        if fps is not None:
            t = self.f_xs.render(f"{fps:4.1f} FPS", True, GREEN)
            pygame.draw.rect(self.canvas, BLACK, (4, 4, 88, 22))
            self.canvas.blit(t, (8, 6))

        return self.canvas

    # ------------------------------------------------------------------
    # PFD / ATTITUDE PAGE (Full-bleed horizon + translucent tapes)
    # ------------------------------------------------------------------
    def _draw_pfd(self, state: G5State, demo_banner: bool = False) -> None:
        self._draw_horizon(state)
        self._draw_flight_director(state)
        self._draw_bank_scale(state)
        self._draw_aircraft_symbol()
        self._draw_slip_ball(state)
        self._draw_cdi_scales_pfd(state)
        self._draw_airspeed_tape(state)
        self._draw_altitude_tape(state)
        self._draw_vsi_tape(state)
        self._draw_ap_scoreboard(state)
        self._draw_heading_tape(state)
        self._draw_pfd_bottom_bar(state, demo_banner=demo_banner)

    def _draw_horizon(self, state: G5State) -> None:
        pitch = _clamp(state.pitch_deg, -45.0, 45.0) if state.connected else 0.0
        roll = _clamp(state.roll_deg, -85.0, 85.0) if state.connected else 0.0

        px_per_deg = 5.4
        rad = math.radians(-roll)
        cos_r = math.cos(rad)
        sin_r = math.sin(rad)

        def rot_pt(lx: float, ly: float) -> tuple[int, int]:
            ly_p = ly + pitch * px_per_deg
            rx = lx * cos_r - ly_p * sin_r
            ry = lx * sin_r + ly_p * cos_r
            return int(round(CX + rx)), int(round(CY + ry))

        att = self.att_surf
        att.fill(SKY_BLUE)
        big = 960.0
        ground_poly = [
            rot_pt(-big, 0.0),
            rot_pt(big, 0.0),
            rot_pt(big, big),
            rot_pt(-big, big),
        ]
        pygame.draw.polygon(att, GROUND_BROWN, ground_poly)
        pygame.draw.line(att, WHITE, rot_pt(-big, 0.0), rot_pt(big, 0.0), 3)

        ladder_clip = pygame.Rect(130, 132, 356, 234)
        prev_att_clip = att.get_clip()
        att.set_clip(ladder_clip)
        for deg in (-30, -20, -15, -10, -5, -2.5, 2.5, 5, 10, 15, 20, 30):
            ly = -deg * px_per_deg
            if abs(ly + pitch * px_per_deg) > 135:
                continue
            half_w = 46 if abs(deg) % 10 == 0 else (28 if abs(deg) % 5 == 0 else 15)
            pygame.draw.line(att, WHITE, rot_pt(-half_w, ly), rot_pt(half_w, ly), 2)
            lbl = self._pitch_lbls.get(abs(int(deg))) if deg == int(deg) else None
            if lbl is not None:
                att.blit(lbl, lbl.get_rect(center=rot_pt(-half_w - 20, ly)))
                att.blit(lbl, lbl.get_rect(center=rot_pt(half_w + 20, ly)))
        att.set_clip(prev_att_clip)

        self.canvas.blit(att, (0, 0))

    def _draw_flight_director(self, state: G5State) -> None:
        if not state.connected or state.fd_mode < 0.5:
            return
        surf = self.canvas
        dpitch = _clamp(state.fd_pitch_deg - state.pitch_deg, -20.0, 20.0)
        droll = _clamp(state.fd_roll_deg - state.roll_deg, -35.0, 35.0)
        cy_fd = CY - dpitch * 5.4
        rad = math.radians(droll)
        cos_r, sin_r = math.cos(rad), math.sin(rad)

        def fpt(lx: float, ly: float) -> tuple[int, int]:
            rx = lx * cos_r - ly * sin_r
            ry = lx * sin_r + ly * cos_r
            return int(round(CX + rx)), int(round(cy_fd + ry))

        vbar_left = [fpt(0, -3), fpt(-58, 22), fpt(-58, 30), fpt(0, 6)]
        vbar_right = [fpt(0, -3), fpt(58, 22), fpt(58, 30), fpt(0, 6)]
        for poly in (vbar_left, vbar_right):
            pygame.draw.polygon(surf, MAGENTA, poly)
            pygame.draw.polygon(surf, BLACK, poly, 2)

    def _draw_bank_scale(self, state: G5State) -> None:
        surf = self.canvas
        r = 138
        for deg in (-60, -45, -30, -20, -10, 0, 10, 20, 30, 45, 60):
            if deg == 0:
                pygame.draw.polygon(
                    surf,
                    WHITE,
                    [(CX, CY - r - 2), (CX - 8, CY - r - 15), (CX + 8, CY - r - 15)],
                )
            else:
                a = math.radians(-90 + deg)
                tick_len = 14 if abs(deg) in (30, 60) else (10 if abs(deg) == 45 else 8)
                x1 = CX + (r + 1) * math.cos(a)
                y1 = CY + (r + 1) * math.sin(a)
                x2 = CX + (r + tick_len) * math.cos(a)
                y2 = CY + (r + tick_len) * math.sin(a)
                w = 3 if abs(deg) in (30, 45, 60) else 2
                pygame.draw.line(surf, WHITE, (x1, y1), (x2, y2), w)

        roll = _clamp(state.roll_deg, -65.0, 65.0) if state.connected else 0.0
        rad = math.radians(-roll)
        cos_r = math.cos(rad)
        sin_r = math.sin(rad)

        def rpt(lx: float, ly: float) -> tuple[int, int]:
            return int(round(CX + lx * cos_r - ly * sin_r)), int(
                round(CY + lx * sin_r + ly * cos_r)
            )

        pygame.draw.polygon(surf, WHITE, [rpt(0, -r + 2), rpt(-9, -r + 16), rpt(9, -r + 16)])

    def _draw_aircraft_symbol(self) -> None:
        surf = self.canvas
        left_wing = [(CX - 74, CY - 2), (CX - 38, CY - 2), (CX - 38, CY + 6), (CX - 46, CY + 6), (CX - 46, CY + 2), (CX - 74, CY + 2)]
        right_wing = [(CX + 74, CY - 2), (CX + 38, CY - 2), (CX + 38, CY + 6), (CX + 46, CY + 6), (CX + 46, CY + 2), (CX + 74, CY + 2)]
        chevron = [(CX, CY), (CX - 28, CY + 16), (CX - 19, CY + 16), (CX, CY + 6), (CX + 19, CY + 16), (CX + 28, CY + 16)]
        for poly in (left_wing, right_wing, chevron):
            pygame.draw.polygon(surf, YELLOW, poly)
            pygame.draw.polygon(surf, BLACK, poly, 2)

    def _draw_slip_ball(self, state: G5State) -> None:
        surf = self.canvas
        sx, sy, sw, sh = CX - 72, 408, 144, 26
        surf.blit(self._ov_slip, (sx, sy))
        pygame.draw.rect(surf, LIGHT_GRAY, (sx, sy, sw, sh), 1, border_radius=12)

        slip_px = _clamp(state.slip_deg * 8.0, -52.0, 52.0) if state.connected else 0.0
        bx = int(round(CX + slip_px))
        by = sy + sh // 2
        pygame.draw.circle(surf, WHITE, (bx, by), 9)
        pygame.draw.circle(surf, DIM_GRAY, (bx - 2, by - 2), 9, 1)

        # Center cage vertical reference lines
        pygame.draw.line(surf, WHITE, (CX - 12, sy + 2), (CX - 12, sy + sh - 3), 2)
        pygame.draw.line(surf, WHITE, (CX + 12, sy + 2), (CX + 12, sy + sh - 3), 2)

    def _draw_ap_scoreboard(self, state: G5State) -> None:
        surf = self.canvas
        ax, ay, aw, ah = 112, 0, 392, 26
        surf.blit(self._ov_ap, (ax, ay))
        pygame.draw.line(surf, DIM_GRAY, (ax, ay + ah), (ax + aw, ay + ah), 1)

        if state.connected:
            # Lateral mode
            if state.ap_nav_status >= 2:
                lat_txt, lat_col = ("GPS" if state.is_gps_source else "LOC"), GREEN
            elif state.ap_hdg_status >= 2:
                lat_txt, lat_col = "HDG", GREEN
            elif state.ap_nav_status >= 1:
                lat_txt, lat_col = "NAV", WHITE
            elif state.fd_mode >= 1:
                lat_txt, lat_col = "ROL", GREEN
            else:
                lat_txt, lat_col = "", WHITE

            if lat_txt:
                s = self.f_xs.render(lat_txt, True, lat_col)
                surf.blit(s, (ax + 12, 4))

            # AP / FD center
            if state.fd_mode >= 2:
                ap_s = self.f_xs.render("AP", True, GREEN)
                surf.blit(ap_s, ap_s.get_rect(center=(CX - 28, 13)))
            if state.fd_mode >= 1:
                fd_s = self.f_xs.render("FD", True, GREEN)
                surf.blit(fd_s, fd_s.get_rect(center=(CX + 16, 13)))

            # Vertical active/armed
            if state.ap_gs_status >= 2:
                vert_txt, vert_col = "GS", GREEN
            elif state.ap_alt_status >= 2:
                vert_txt, vert_col = "ALT", GREEN
            elif state.ap_vs_status >= 2:
                vert_txt, vert_col = "VS", GREEN
            elif state.fd_mode >= 1:
                vert_txt, vert_col = "PIT", GREEN
            else:
                vert_txt, vert_col = "", WHITE

            if vert_txt:
                vs = self.f_xs.render(vert_txt, True, vert_col)
                surf.blit(vs, (ax + 240, 4))

            if state.ap_alt_status == 1 and vert_txt != "ALT":
                arms = self.f_xs.render("ALTS", True, WHITE)
                surf.blit(arms, (ax + 286, 4))

        # Battery / Power status icon on scoreboard right
        bx, by = ax + aw - 38, 6
        b_col = GREEN if state.bus_volts >= 11.5 else AMBER
        pygame.draw.rect(surf, b_col, (bx, by, 26, 14), 1)
        pygame.draw.rect(surf, b_col, (bx + 26, by + 4, 3, 6))
        fill_w = 22 if state.bus_volts >= 11.5 else 12
        pygame.draw.rect(surf, b_col, (bx + 2, by + 2, fill_w, 10))
        if state.bus_volts >= 11.5:
            # Charging lightning bolt
            pygame.draw.polygon(
                surf, BLACK, [(bx + 14, by + 1), (bx + 9, by + 7), (bx + 13, by + 7), (bx + 11, by + 13), (bx + 18, by + 6), (bx + 14, by + 6)]
            )

    def _draw_heading_tape(self, state: G5State) -> None:
        surf = self.canvas
        hx, hy, hw, hh = 112, 26, 392, 54
        surf.blit(self._ov_hdg, (hx, hy))
        pygame.draw.line(surf, DIM_GRAY, (hx, hy + hh), (hx + hw, hy + hh), 2)

        hdg = _norm_deg(state.heading_deg) if state.connected else 360.0
        hcx = CX
        px_per_deg = 4.6

        prev_clip = surf.get_clip()
        surf.set_clip(pygame.Rect(hx, hy, hw, hh))

        start_deg = int(math.floor(hdg - 50)) // 5 * 5
        end_deg = int(math.ceil(hdg + 50)) // 5 * 5
        for d in range(start_deg, end_deg + 1, 5):
            xd = int(round(hcx + (d - hdg) * px_per_deg))
            if xd < hx - 20 or xd > hx + hw + 20:
                continue
            d_mod = int(d) % 360
            if d_mod % 10 == 0:
                pygame.draw.line(surf, WHITE, (xd, hy + hh - 13), (xd, hy + hh - 1), 2)
                t = self._hdg_lbls.get(d_mod)
                if t is not None:
                    surf.blit(t, t.get_rect(center=(xd, hy + 24)))
            else:
                pygame.draw.line(surf, LIGHT_GRAY, (xd, hy + hh - 8), (xd, hy + hh - 1), 1)

        # Ground Track Magenta Diamond
        if state.connected:
            xt = int(round(hcx + _angle_diff(state.ground_track_mag_deg, hdg) * px_per_deg))
            xt = max(hx + 8, min(hx + hw - 8, xt))
            ym = hy + hh - 7
            pygame.draw.polygon(surf, MAGENTA, [(xt, ym - 6), (xt + 6, ym), (xt, ym + 6), (xt - 6, ym)])
            pygame.draw.polygon(surf, BLACK, [(xt, ym - 6), (xt + 6, ym), (xt, ym + 6), (xt - 6, ym)], 1)

        # Selected Heading Bug (Cyan notch)
        xb = int(round(hcx + _angle_diff(state.heading_bug_deg, hdg) * px_per_deg))
        xb = max(hx + 10, min(hx + hw - 10, xb))
        pygame.draw.polygon(
            surf,
            CYAN,
            [
                (xb - 10, hy + hh - 1),
                (xb - 10, hy + hh - 10),
                (xb - 4, hy + hh - 10),
                (xb, hy + hh - 5),
                (xb + 4, hy + hh - 10),
                (xb + 10, hy + hh - 10),
                (xb + 10, hy + hh - 1),
            ],
        )

        surf.set_clip(prev_clip)

        # Fixed Heading Readout Box + lubber
        pygame.draw.rect(surf, BLACK, (hcx - 46, hy + 3, 92, 34))
        pygame.draw.rect(surf, WHITE, (hcx - 46, hy + 3, 92, 34), 2)
        hdg_str = f"{int(round(hdg)) % 360 or 360:03d}°" if state.connected else "---°"
        ht = self.f_lg.render(hdg_str, True, WHITE)
        surf.blit(ht, ht.get_rect(center=(hcx, hy + 20)))
        pygame.draw.polygon(surf, WHITE, [(hcx, hy + hh - 1), (hcx - 6, hy + hh - 10), (hcx + 6, hy + hh - 10)])

        # Turn Rate Bar below heading tape
        try_y = hy + hh + 2
        if state.connected:
            tr_px = int(round(_clamp(state.turn_rate_deg / 3.0, -1.6, 1.6) * 46.0))
            if tr_px != 0:
                pygame.draw.rect(surf, MAGENTA, (min(hcx, hcx + tr_px), try_y, abs(tr_px), 6))
            for s in (-46, 46):
                pygame.draw.line(surf, WHITE, (hcx + s, try_y - 1), (hcx + s, try_y + 7), 2)

        # Heading bug pill below left end of heading tape (in clear sky)
        hb_str = f"HDG {int(round(state.heading_bug_deg)) % 360 or 360:03d}°"
        pygame.draw.rect(surf, DARK_PANEL, (hx + 4, hy + hh + 6, 100, 24))
        pygame.draw.rect(surf, DIM_GRAY, (hx + 4, hy + hh + 6, 100, 24), 1)
        hbt = self.f_xs.render(hb_str, True, CYAN)
        surf.blit(hbt, hbt.get_rect(center=(hx + 54, hy + hh + 18)))

    def _draw_rolling_digits_ias(self, surf: pygame.Surface, ias: float, red_bg: bool) -> None:
        val = max(0.0, ias)
        whole = int(math.floor(val))
        ones = val - whole + (whole % 10)
        tens_cur = whole // 10
        row_h = 40

        # Draw rolling ones digit
        d0 = int(math.floor(ones)) % 10
        d1 = (d0 + 1) % 10
        frac = ones - math.floor(ones)
        y0 = 23 + int(round(frac * row_h))
        y1 = y0 - row_h

        self._ias_ones_surf.fill(RED if red_bg else BLACK)
        g0 = self._ias_digits[d0]
        g1 = self._ias_digits[d1]
        self._ias_ones_surf.blit(g0, g0.get_rect(center=(13, y0)))
        self._ias_ones_surf.blit(g1, g1.get_rect(center=(13, y1)))
        surf.blit(self._ias_ones_surf, (58, 250 - 23))

        # Draw rolling tens/hundreds when ones is in 9..10
        self._ias_tens_surf.fill(RED if red_bg else BLACK)
        if d0 == 9 and frac > 0.0:
            yt0 = 23 + int(round(frac * row_h))
            yt1 = yt0 - row_h
            t0_txt = str(tens_cur) if tens_cur > 0 else " "
            t1_txt = str(tens_cur + 1)
            st0 = self.f_xl.render(t0_txt, True, WHITE)
            st1 = self.f_xl.render(t1_txt, True, WHITE)
            self._ias_tens_surf.blit(st0, st0.get_rect(midright=(53, yt0)))
            self._ias_tens_surf.blit(st1, st1.get_rect(midright=(53, yt1)))
        else:
            t_txt = str(tens_cur) if tens_cur > 0 else ""
            if t_txt:
                st = self.f_xl.render(t_txt, True, WHITE)
                self._ias_tens_surf.blit(st, st.get_rect(midright=(53, 23)))
        surf.blit(self._ias_tens_surf, (5, 250 - 23))

    def _draw_airspeed_tape(self, state: G5State) -> None:
        surf = self.canvas
        tx, ty, tw, th = 0, 40, 112, 398
        tcy = 250
        surf.blit(self._ov_ias, (tx, ty))
        pygame.draw.line(surf, DIM_GRAY, (tx + tw, ty), (tx + tw, ty + th), 2)

        ias = max(0.0, state.ias_kts) if state.connected else 0.0
        px_per_kt = 5.2
        bar_x = tx + tw - 9

        prev_clip = surf.get_clip()
        surf.set_clip(pygame.Rect(tx, ty, tw, th))

        vs = self.vspeeds

        def y_for_kt(k: float) -> float:
            return tcy - (k - ias) * px_per_kt

        def draw_band(k_lo: float, k_hi: float, color: tuple[int, int, int], x0: int, bw: int) -> None:
            y_top = int(round(y_for_kt(k_hi)))
            y_bot = int(round(y_for_kt(k_lo)))
            if y_bot < ty or y_top > ty + th:
                return
            y0 = max(ty, y_top)
            y1 = min(ty + th, y_bot)
            if y1 > y0:
                pygame.draw.rect(surf, color, (x0, y0, bw, y1 - y0))

        draw_band(vs["red_low_min"], vs["red_low_max"], RED, bar_x, 8)
        draw_band(vs["vs1"], vs["vno"], GREEN, bar_x, 8)
        draw_band(vs["vno"], vs["vne"], YELLOW, bar_x, 8)
        draw_band(vs["vne"], vs["vne"] + 90, RED, bar_x, 8)
        draw_band(vs["vso"], vs["vfe"], WHITE, bar_x - 5, 5)

        min_k = max(0, int((ias - 45) // 5 * 5))
        max_k = int((ias + 45) // 5 * 5) + 5
        for k in range(min_k, max_k + 1, 5):
            yk = int(round(y_for_kt(k)))
            if yk < ty - 14 or yk > ty + th + 14:
                continue
            if k % 10 == 0:
                pygame.draw.line(surf, WHITE, (bar_x - 16, yk), (bar_x - 1, yk), 2)
                txt = self._ias_lbls.get(k) or self.f_md.render(str(k), True, WHITE)
                surf.blit(txt, txt.get_rect(midright=(bar_x - 20, yk)))
            else:
                pygame.draw.line(surf, LIGHT_GRAY, (bar_x - 10, yk), (bar_x - 1, yk), 2)

        # V-Speed bugs
        for spd, col, bsurf in self._vbug_surfs:
            yk = int(round(y_for_kt(spd)))
            if ty + 12 <= yk <= ty + th - 12:
                pygame.draw.rect(surf, BLACK, (bar_x - 22, yk - 10, 20, 20))
                pygame.draw.rect(surf, col, (bar_x - 22, yk - 10, 20, 20), 2)
                surf.blit(bsurf, bsurf.get_rect(center=(bar_x - 12, yk)))

        # 6-second Airspeed Trend Vector
        if state.connected and abs(state.ias_accel_kts_s) >= 0.15:
            trend_px = int(round(_clamp(state.ias_accel_kts_s * 6.0 * px_per_kt, -140.0, 140.0)))
            if trend_px != 0:
                top_t = min(tcy, tcy - trend_px)
                pygame.draw.rect(surf, MAGENTA, (bar_x - 5, top_t, 5, abs(trend_px)))

        surf.set_clip(prev_clip)

        # Large Airspeed Pointer Box with rolling drum
        vne_warn = state.connected and ias >= float(vs["vne"])
        box_pts = [(2, tcy - 27), (86, tcy - 27), (99, tcy), (86, tcy + 27), (2, tcy + 27)]
        pygame.draw.polygon(surf, RED if vne_warn else BLACK, box_pts)
        if state.connected:
            self._draw_rolling_digits_ias(surf, ias, red_bg=vne_warn)
        else:
            dash = self.f_xl.render("---", True, WHITE)
            surf.blit(dash, dash.get_rect(center=(45, tcy)))
        pygame.draw.polygon(surf, WHITE, box_pts, 2)

        # Top TAS box
        pygame.draw.rect(surf, DARK_PANEL, (0, 0, tw, 40))
        pygame.draw.rect(surf, DIM_GRAY, (0, 0, tw, 40), 1)
        tas_val = f"{int(round(state.tas_kts if state.tas_kts > 0 else ias)):d}" if state.connected else "---"
        tas_s = self.f_md.render(tas_val, True, WHITE)
        surf.blit(self._lbl_tas, (6, 11))
        surf.blit(tas_s, tas_s.get_rect(midright=(tw - 6, 20)))

        # Bottom GS box
        pygame.draw.rect(surf, DARK_PANEL, (0, 438, tw, 42))
        pygame.draw.rect(surf, DIM_GRAY, (0, 438, tw, 42), 1)
        gs_s = self.f_md.render(f"{int(round(state.groundspeed_kts)):d}" if state.connected else "---", True, MAGENTA)
        surf.blit(self._lbl_gs, (8, 450))
        surf.blit(gs_s, gs_s.get_rect(midright=(tw - 6, 459)))

    def _draw_rolling_digits_alt(self, surf: pygame.Surface, alt: float) -> None:
        neg = alt < 0.0
        abs_alt = abs(alt)
        step = int(math.floor(abs_alt / 20.0))
        frac = (abs_alt - step * 20.0) / 20.0
        cur_20 = (step % 5) * 20
        next_20 = ((step + 1) % 5) * 20
        hund_cur = step // 5

        row_h_tens = 36
        y0 = 26 + int(round(frac * row_h_tens))
        y1 = y0 - row_h_tens
        self._alt_tens_surf.fill(BLACK)
        g0 = self._alt20_lbls[cur_20]
        g1 = self._alt20_lbls[next_20]
        self._alt_tens_surf.blit(g0, g0.get_rect(center=(17, y0)))
        self._alt_tens_surf.blit(g1, g1.get_rect(center=(17, y1)))
        surf.blit(self._alt_tens_surf, (580, 250 - 26))

        self._alt_hund_surf.fill(BLACK)
        prefix = "-" if neg else ""
        if cur_20 == 80 and frac > 0.0:
            row_h_h = 34
            yh0 = 20 + int(round(frac * row_h_h))
            yh1 = yh0 - row_h_h
            s0 = self.f_lg.render(f"{prefix}{hund_cur:d}", True, WHITE)
            s1 = self.f_lg.render(f"{prefix}{hund_cur + 1:d}", True, WHITE)
            self._alt_hund_surf.blit(s0, s0.get_rect(midright=(56, yh0)))
            self._alt_hund_surf.blit(s1, s1.get_rect(midright=(56, yh1)))
        else:
            s0 = self.f_lg.render(f"{prefix}{hund_cur:d}", True, WHITE)
            self._alt_hund_surf.blit(s0, s0.get_rect(midright=(56, 20)))
        surf.blit(self._alt_hund_surf, (520, 250 - 20))

    def _draw_altitude_tape(self, state: G5State) -> None:
        surf = self.canvas
        tx, ty, tw, th = 504, 40, 114, 398
        tcy = 250
        surf.blit(self._ov_alt, (tx, ty))
        pygame.draw.line(surf, DIM_GRAY, (tx, ty), (tx, ty + th), 2)

        alt = state.altitude_ft if state.connected else 0.0
        px_per_ft = 0.68

        prev_clip = surf.get_clip()
        surf.set_clip(pygame.Rect(tx, ty, tw, th))

        def y_for_alt(a: float) -> float:
            return tcy - (a - alt) * px_per_ft

        min_a = int((alt - 340) // 20 * 20)
        max_a = int((alt + 340) // 20 * 20) + 20
        for a in range(min_a, max_a + 1, 20):
            ya = int(round(y_for_alt(a)))
            if ya < ty - 16 or ya > ty + th + 16:
                continue
            if a % 100 == 0:
                pygame.draw.line(surf, WHITE, (tx + 1, ya), (tx + 15, ya), 2)
                lbl = self.f_sm.render(str(a), True, WHITE)
                surf.blit(lbl, lbl.get_rect(midleft=(tx + 18, ya)))
            else:
                pygame.draw.line(surf, LIGHT_GRAY, (tx + 1, ya), (tx + 8, ya), 2)

        # Altitude Bug notch
        yb = int(round(y_for_alt(state.altitude_bug_ft)))
        yb = max(ty + 6, min(ty + th - 6, yb))
        bug_poly = [
            (tx, yb - 12),
            (tx + 12, yb - 12),
            (tx + 12, yb - 5),
            (tx + 5, yb),
            (tx + 12, yb + 5),
            (tx + 12, yb + 12),
            (tx, yb + 12),
        ]
        pygame.draw.polygon(surf, CYAN, bug_poly)

        surf.set_clip(prev_clip)

        # Garmin step-cutout rolling-drum altimeter box
        step_pts = [
            (tx + 3, tcy),
            (tx + 15, tcy - 22),
            (tx + 75, tcy - 22),
            (tx + 75, tcy - 28),
            (tx + 112, tcy - 28),
            (tx + 112, tcy + 28),
            (tx + 75, tcy + 28),
            (tx + 75, tcy + 22),
            (tx + 15, tcy + 22),
        ]
        pygame.draw.polygon(surf, BLACK, step_pts)
        if state.connected:
            self._draw_rolling_digits_alt(surf, alt)
        else:
            dash = self.f_lg.render("-----", True, WHITE)
            surf.blit(dash, dash.get_rect(center=(tx + 62, tcy)))
        pygame.draw.polygon(surf, WHITE, step_pts, 2)

        # Top Selected Altitude Bug box
        pygame.draw.rect(surf, DARK_PANEL, (tx, 0, tw + 22, 40))
        pygame.draw.rect(surf, DIM_GRAY, (tx, 0, tw + 22, 40), 1)
        ab_val = self.f_md.render(f"{int(round(state.altitude_bug_ft)):d}", True, CYAN)
        surf.blit(self._lbl_alt, (tx + 6, 11))
        surf.blit(ab_val, ab_val.get_rect(midright=(W - 6, 20)))

        # Bottom Baro setting box
        pygame.draw.rect(surf, DARK_PANEL, (tx, 438, tw + 22, 42))
        pygame.draw.rect(surf, DIM_GRAY, (tx, 438, tw + 22, 42), 1)
        baro_str = f"{state.baro_inhg:.2f}" if state.connected else "--.--"
        baro_txt = self.f_md.render(baro_str, True, CYAN)
        surf.blit(baro_txt, baro_txt.get_rect(center=(tx + (tw + 22) // 2, 459)))

    def _draw_vsi_tape(self, state: G5State) -> None:
        surf = self.canvas
        vx, vy, vw, vh = W - 22, 64, 22, 350
        vcy = vy + vh // 2
        pygame.draw.rect(surf, BLACK, (vx, 40, vw, 398))
        pygame.draw.line(surf, DIM_GRAY, (vx, 40), (vx, 438), 1)

        max_fpm = 2000.0
        half_h = vh // 2 - 10
        for fpm in (-2000, -1000, -500, 0, 500, 1000, 2000):
            y = int(round(vcy - (fpm / max_fpm) * half_h))
            w = 12 if fpm % 1000 == 0 else 7
            pygame.draw.line(
                surf, WHITE if fpm == 0 else LIGHT_GRAY, (vx + 2, y), (vx + 2 + w, y), 2 if fpm == 0 else 1
            )

        if state.connected:
            vsi = _clamp(state.vsi_fpm, -max_fpm, max_fpm)
            y_bar = int(round(vcy - (vsi / max_fpm) * half_h))
            top = min(vcy, y_bar)
            bot = max(vcy, y_bar)
            if bot > top:
                pygame.draw.rect(surf, MAGENTA, (vx + 4, top, 10, bot - top))
            if abs(state.vsi_fpm) >= 100:
                val_str = f"{int(round(state.vsi_fpm / 100.0) * 100):+d}"
                v_txt = self.f_xs.render(val_str, True, MAGENTA)
                by = 44 if state.vsi_fpm > 0 else 412
                box = pygame.Rect(vx - 54, by, 72, 22)
                pygame.draw.rect(surf, BLACK, box)
                pygame.draw.rect(surf, MAGENTA, box, 1)
                surf.blit(v_txt, v_txt.get_rect(center=box.center))

    def _draw_cdi_scales_pfd(self, state: G5State) -> None:
        if not state.connected:
            return
        surf = self.canvas
        nav_col = MAGENTA if state.is_gps_source else GREEN

        if state.hsi_h_active >= 0.5:
            scale_y = 382
            pygame.draw.rect(surf, BLACK, (CX - 82, scale_y - 11, 164, 22))
            pygame.draw.rect(surf, DIM_GRAY, (CX - 82, scale_y - 11, 164, 22), 1)
            for d in (-2, -1, 1, 2):
                pygame.draw.circle(surf, WHITE, (CX + d * 30, scale_y), 4, 1)
            pygame.draw.line(surf, WHITE, (CX, scale_y - 8), (CX, scale_y + 8), 2)
            dx = int(round(_clamp(state.hdef_dots, -2.5, 2.5) * 30.0))
            pygame.draw.polygon(
                surf,
                nav_col,
                [(CX + dx, scale_y - 8), (CX + dx + 8, scale_y), (CX + dx, scale_y + 8), (CX + dx - 8, scale_y)],
            )

        if state.hsi_v_active >= 0.5:
            gx = 486
            pygame.draw.rect(surf, BLACK, (gx - 11, CY - 82, 22, 164))
            pygame.draw.rect(surf, DIM_GRAY, (gx - 11, CY - 82, 22, 164), 1)
            for d in (-2, -1, 1, 2):
                pygame.draw.circle(surf, WHITE, (gx, CY + d * 30), 4, 1)
            pygame.draw.line(surf, WHITE, (gx - 8, CY), (gx + 8, CY), 2)
            dy = int(round(_clamp(state.vdef_dots, -2.5, 2.5) * 30.0))
            pygame.draw.polygon(
                surf,
                nav_col,
                [(gx, CY + dy - 8), (gx + 8, CY + dy), (gx, CY + dy + 8), (gx - 8, CY + dy)],
            )

    def _draw_pfd_bottom_bar(self, state: G5State, demo_banner: bool) -> None:
        surf = self.canvas
        surf.blit(self._ov_bot, (112, 446))
        pygame.draw.line(surf, DIM_GRAY, (112, 446), (504, 446), 1)

        if self.show_knob_badge or self.menu_open:
            rect = pygame.Rect(118, 449, 134, 27)
            pygame.draw.rect(surf, DARK_PANEL, rect)
            pygame.draw.rect(surf, CYAN, rect, 1)
            kt = self.f_xs.render(f"KNOB: {self.active_knob_mode()}", True, CYAN)
            surf.blit(kt, kt.get_rect(center=rect.center))

        if state.connected:
            oat_s = self.f_xs.render(f"OAT {int(round(state.oat_c)):d}°C", True, LIGHT_GRAY)
            surf.blit(oat_s, oat_s.get_rect(center=(CX + 32, 462)))

        if demo_banner:
            drect = pygame.Rect(422, 449, 76, 27)
            pygame.draw.rect(surf, DARK_PANEL, drect)
            pygame.draw.rect(surf, AMBER, drect, 2)
            surf.blit(self._lbl_demo, self._lbl_demo.get_rect(center=drect.center))

    # ------------------------------------------------------------------
    # HSI PAGE (High-legibility 3.5" cockpit scale + VLOC/GPS + Wind + Bearings)
    # ------------------------------------------------------------------
    def _draw_bearing_pointer(
        self, rcx: int, rcy: int, rel_deg: float, double_line: bool
    ) -> None:
        surf = self.canvas
        a = math.radians(rel_deg - 90.0)
        ux, uy = math.cos(a), math.sin(a)
        px, py = -uy, ux

        r_in, r_out = 72, 152
        if not double_line:
            p1 = (rcx + r_in * ux, rcy + r_in * uy)
            p2 = (rcx + r_out * ux, rcy + r_out * uy)
            t1 = (rcx - r_in * ux, rcy - r_in * uy)
            t2 = (rcx - r_out * ux, rcy - r_out * uy)
            pygame.draw.line(surf, CYAN, p1, p2, 3)
            pygame.draw.line(surf, CYAN, t1, t2, 3)
            tip = (rcx + (r_out + 4) * ux, rcy + (r_out + 4) * uy)
            w1 = (rcx + (r_out - 12) * ux + 8 * px, rcy + (r_out - 12) * uy + 8 * py)
            w2 = (rcx + (r_out - 12) * ux - 8 * px, rcy + (r_out - 12) * uy - 8 * py)
            pygame.draw.lines(surf, CYAN, False, [w1, tip, w2], 3)
        else:
            for side in (-4.0, 4.0):
                p1 = (rcx + r_in * ux + side * px, rcy + r_in * uy + side * py)
                p2 = (rcx + (r_out - 10) * ux + side * px, rcy + (r_out - 10) * uy + side * py)
                t1 = (rcx - r_in * ux + side * px, rcy - r_in * uy + side * py)
                t2 = (rcx - r_out * ux + side * px, rcy - r_out * uy + side * py)
                pygame.draw.line(surf, CYAN, p1, p2, 2)
                pygame.draw.line(surf, CYAN, t1, t2, 2)
            tip = (rcx + (r_out + 4) * ux, rcy + (r_out + 4) * uy)
            w1 = (rcx + (r_out - 14) * ux + 9 * px, rcy + (r_out - 14) * uy + 9 * py)
            w2 = (rcx + (r_out - 14) * ux - 9 * px, rcy + (r_out - 14) * uy - 9 * py)
            pygame.draw.lines(surf, CYAN, False, [w1, tip, w2], 2)

    def _bearing_deg(self, state: G5State, mode: str) -> float | None:
        if not state.connected or mode == "OFF":
            return None
        if mode == "NAV1":
            return state.nav1_rel_brg_deg
        if mode == "NAV2":
            return state.nav2_rel_brg_deg
        if mode == "GPS":
            return state.gps_rel_brg_deg
        return None

    def _draw_hsi(self, state: G5State, demo_banner: bool = False) -> None:
        surf = self.canvas
        surf.fill(BLACK)
        rcx, rcy, rr = 320, 256, 164
        hdg = _norm_deg(state.heading_deg) if state.connected else 360.0
        nav_col = MAGENTA if state.is_gps_source else GREEN

        pygame.draw.circle(surf, DARK_PANEL, (rcx, rcy), rr)
        pygame.draw.circle(surf, LIGHT_GRAY, (rcx, rcy), rr, 2)
        pygame.draw.circle(surf, LIGHT_GRAY, (rcx, rcy), 70, 1)

        # Compass card ticks & 30-deg labels
        for deg in range(0, 360, 5):
            rel = math.radians(deg - hdg - 90.0)
            cos_a, sin_a = math.cos(rel), math.sin(rel)
            tlen = 15 if deg % 10 == 0 else 8
            p1 = (rcx + (rr - 2) * cos_a, rcy + (rr - 2) * sin_a)
            p2 = (rcx + (rr - 2 - tlen) * cos_a, rcy + (rr - 2 - tlen) * sin_a)
            pygame.draw.line(surf, WHITE, p1, p2, 3 if deg % 30 == 0 else 1)

            if deg % 30 == 0:
                lbl = self._hsi_lbls[deg]
                lx = rcx + (rr - 35) * cos_a
                ly = rcy + (rr - 35) * sin_a
                rot_lbl = pygame.transform.rotate(lbl, hdg - deg)
                surf.blit(rot_lbl, rot_lbl.get_rect(center=(lx, ly)))

        # Top Heading readout + lubber
        pygame.draw.rect(surf, BLACK, (260, 8, 120, 48))
        pygame.draw.rect(surf, WHITE, (260, 8, 120, 48), 2)
        hdg_str = f"{int(round(hdg)) % 360 or 360:03d}°" if state.connected else "---°"
        ht = self.f_lg.render(hdg_str, True, WHITE)
        surf.blit(ht, ht.get_rect(center=(rcx, 32)))
        pygame.draw.polygon(surf, WHITE, [(rcx, rcy - rr - 2), (rcx - 8, rcy - rr - 15), (rcx + 8, rcy - rr - 15)])

        # Cyan Heading Bug on perimeter
        rel_bug = math.radians(state.heading_bug_deg - hdg - 90.0)
        ux_b, uy_b = math.cos(rel_bug), math.sin(rel_bug)
        px_b, py_b = -uy_b, ux_b
        r_out, r_in = rr + 5, rr - 9
        pygame.draw.polygon(
            surf,
            CYAN,
            [
                (rcx + r_out * ux_b - 11 * px_b, rcy + r_out * uy_b - 11 * py_b),
                (rcx + r_out * ux_b + 11 * px_b, rcy + r_out * uy_b + 11 * py_b),
                (rcx + r_in * ux_b + 11 * px_b, rcy + r_in * uy_b + 11 * py_b),
                (rcx + r_in * ux_b + 5 * px_b, rcy + r_in * uy_b + 5 * py_b),
                (rcx + (r_in + 6) * ux_b, rcy + (r_in + 6) * uy_b),
                (rcx + r_in * ux_b - 5 * px_b, rcy + r_in * uy_b - 5 * py_b),
                (rcx + r_in * ux_b - 11 * px_b, rcy + r_in * uy_b - 11 * py_b),
            ],
        )

        if state.connected:
            # Cyan Bearing Pointers 1 & 2 (behind primary course needle)
            b1 = self._bearing_deg(state, self.brg1_mode)
            if b1 is not None:
                self._draw_bearing_pointer(rcx, rcy, b1, double_line=False)
            b2 = self._bearing_deg(state, self.brg2_mode)
            if b2 is not None:
                self._draw_bearing_pointer(rcx, rcy, b2, double_line=True)

            # Ground track dashed magenta radial line + outer triangle
            trk_rad = math.radians(state.ground_track_mag_deg - hdg - 90.0)
            tx_u, ty_u = math.cos(trk_rad), math.sin(trk_rad)
            tx_p, ty_p = -ty_u, tx_u
            for r0 in range(18, rr - 14, 14):
                r1 = min(r0 + 7, rr - 14)
                pygame.draw.line(
                    surf,
                    MAGENTA,
                    (rcx + r0 * tx_u, rcy + r0 * ty_u),
                    (rcx + r1 * tx_u, rcy + r1 * ty_u),
                    2,
                )
            tri_r = rr - 2
            pygame.draw.polygon(
                surf,
                MAGENTA,
                [
                    (rcx + tri_r * tx_u, rcy + tri_r * ty_u),
                    (rcx + (tri_r - 12) * tx_u + 7 * tx_p, rcy + (tri_r - 12) * ty_u + 7 * ty_p),
                    (rcx + (tri_r - 12) * tx_u - 7 * tx_p, rcy + (tri_r - 12) * ty_u - 7 * ty_p),
                ],
            )

            # Primary Course Pointer, CDI, and TO/FROM in GPS (Magenta) / VLOC (Green)
            crs_rad = math.radians(state.obs_deg - hdg - 90.0)
            ux, uy = math.cos(crs_rad), math.sin(crs_rad)
            px, py = -uy, ux

            p_tip = (rcx + (rr - 16) * ux, rcy + (rr - 16) * uy)
            p_f_in = (rcx + 56 * ux, rcy + 56 * uy)
            p_tail = (rcx - (rr - 18) * ux, rcy - (rr - 18) * uy)
            p_b_in = (rcx - 56 * ux, rcy - 56 * uy)
            pygame.draw.line(surf, nav_col, p_f_in, p_tip, 5)
            pygame.draw.line(surf, nav_col, p_b_in, p_tail, 5)
            ah1 = (p_tip[0] - 16 * ux + 9 * px, p_tip[1] - 16 * uy + 9 * py)
            ah2 = (p_tip[0] - 16 * ux - 9 * px, p_tip[1] - 16 * uy - 9 * py)
            pygame.draw.polygon(surf, nav_col, [p_tip, ah1, ah2])

            for d in (-2, -1, 1, 2):
                pygame.draw.circle(surf, WHITE, (int(rcx + d * 24 * px), int(rcy + d * 24 * py)), 4, 1)

            if state.hsi_h_active >= 0.5:
                off = _clamp(state.hdef_dots, -2.5, 2.5) * 24.0
                c1 = (rcx + off * px + 48 * ux, rcy + off * py + 48 * uy)
                c2 = (rcx + off * px - 48 * ux, rcy + off * py - 48 * uy)
                pygame.draw.line(surf, nav_col, c1, c2, 5)

            tf = int(round(state.to_from))
            if tf in (1, 2):
                s = 1 if tf == 1 else -1
                tp = (rcx + s * 38 * ux, rcy + s * 38 * uy)
                t1 = (rcx + s * 22 * ux + 9 * px, rcy + s * 22 * uy + 9 * py)
                t2 = (rcx + s * 22 * ux - 9 * px, rcy + s * 22 * uy - 9 * py)
                pygame.draw.polygon(surf, nav_col, [tp, t1, t2])

            # Nav source annunciator pill (GPS / VLOC1 / VLOC2)
            src_s = self.f_sm.render(state.nav_source_label, True, nav_col)
            s_rect = src_s.get_rect(center=(rcx - 38, rcy - 36))
            pygame.draw.rect(surf, DARK_PANEL, s_rect.inflate(10, 4))
            surf.blit(src_s, s_rect)

            # Vertical Glideslope / VNAV indicator (clear of right boxes: y = 176..336 at x = 626)
            if state.hsi_v_active >= 0.5:
                gx = W - 22
                pygame.draw.rect(surf, DARK_PANEL, (gx - 12, rcy - 78, 24, 156))
                pygame.draw.rect(surf, DIM_GRAY, (gx - 12, rcy - 78, 24, 156), 1)
                for d in (-2, -1, 1, 2):
                    pygame.draw.circle(surf, WHITE, (gx, rcy + d * 28), 4, 1)
                pygame.draw.line(surf, WHITE, (gx - 8, rcy), (gx + 8, rcy), 2)
                dy = int(round(_clamp(state.vdef_dots, -2.5, 2.5) * 28.0))
                pygame.draw.polygon(
                    surf, nav_col, [(gx, rcy + dy - 8), (gx + 8, rcy + dy), (gx, rcy + dy + 8), (gx - 8, rcy + dy)]
                )

        # Center miniature aircraft symbol
        pygame.draw.line(surf, WHITE, (rcx, rcy - 15), (rcx, rcy + 15), 3)
        pygame.draw.line(surf, WHITE, (rcx - 15, rcy), (rcx + 15, rcy), 3)
        pygame.draw.line(surf, WHITE, (rcx - 7, rcy + 11), (rcx + 7, rcy + 11), 2)

        # Large Corner & Side Data Boxes
        self._draw_corner_box(8, 8, 136, 60, self._lbl_hdg, f"{int(round(state.heading_bug_deg)) % 360 or 360:03d}°", CYAN)
        self._draw_corner_box(W - 144, 8, 136, 60, self._lbl_crs, f"{int(round(state.obs_deg)) % 360 or 360:03d}°", nav_col)

        # Wind Vector box (left under HDG)
        self._draw_wind_box(8, 76, 136, 56, state, hdg)

        # DIST box (right under CRS)
        dist_str = f"{state.active_dist_nm:.1f} NM" if (state.connected and state.active_dist_nm > 0.05) else "--.- NM"
        self._draw_corner_box(W - 144, 76, 136, 56, self._lbl_dist, dist_str, nav_col, val_font=self.f_sm)

        # Bottom GS & ALT boxes
        self._draw_corner_box(
            8, 378, 136, 60, self._lbl_gs, f"{int(round(state.groundspeed_kts)):d} KT" if state.connected else "--- KT", MAGENTA, val_font=self.f_md
        )
        self._draw_corner_box(
            W - 144, 378, 136, 60, self._lbl_alt, f"{int(round(state.altitude_ft)):d}" if state.connected else "-----", WHITE
        )

        # Bottom status row
        if self.show_knob_badge or self.menu_open:
            krect = pygame.Rect(8, 446, 148, 28)
            pygame.draw.rect(surf, DARK_PANEL, krect)
            pygame.draw.rect(surf, CYAN, krect, 1)
            kt = self.f_xs.render(f"KNOB: {self.active_knob_mode()}", True, CYAN)
            surf.blit(kt, kt.get_rect(center=krect.center))

        if demo_banner:
            drect = pygame.Rect(CX - 42, 446, 84, 28)
            pygame.draw.rect(surf, DARK_PANEL, drect)
            pygame.draw.rect(surf, AMBER, drect, 2)
            surf.blit(self._lbl_demo, self._lbl_demo.get_rect(center=drect.center))

        # Active bearing & battery status pill (bottom right)
        brg_parts = []
        if self.brg1_mode != "OFF":
            brg_parts.append(f"B1:{self.brg1_mode}")
        if self.brg2_mode != "OFF":
            brg_parts.append(f"B2:{self.brg2_mode}")
        brg_txt = " ".join(brg_parts) if brg_parts else "BRG: OFF"
        brect = pygame.Rect(W - 166, 446, 158, 28)
        pygame.draw.rect(surf, DARK_PANEL, brect)
        pygame.draw.rect(surf, DIM_GRAY, brect, 1)
        bt = self.f_xs.render(brg_txt, True, CYAN if brg_parts else LIGHT_GRAY)
        surf.blit(bt, bt.get_rect(center=brect.center))

    def _draw_wind_box(self, x: int, y: int, w: int, h: int, state: G5State, hdg: float) -> None:
        surf = self.canvas
        pygame.draw.rect(surf, DARK_PANEL, (x, y, w, h))
        pygame.draw.rect(surf, DIM_GRAY, (x, y, w, h), 1)
        surf.blit(self._lbl_wind, (x + 8, y + 5))

        if not state.connected:
            wt = self.f_sm.render("---", True, LIGHT_GRAY)
            surf.blit(wt, wt.get_rect(midright=(x + w - 8, y + 38)))
            return

        wspd = state.wind_speed_kts
        if wspd < 2.0:
            wt = self.f_sm.render("CALM", True, LIGHT_GRAY)
            surf.blit(wt, wt.get_rect(center=(x + w // 2, y + 38)))
            return

        # Arrow shows wind movement direction (downwind vector = wind_from + 180 relative to heading)
        acx, acy = x + 28, y + 37
        wa = math.radians(state.wind_dir_mag_deg - hdg + 180.0 - 90.0)
        ux, uy = math.cos(wa), math.sin(wa)
        px, py = -uy, ux
        p0 = (acx - 11 * ux, acy - 11 * uy)
        p1 = (acx + 11 * ux, acy + 11 * uy)
        pygame.draw.line(surf, WHITE, p0, p1, 2)
        pygame.draw.polygon(
            surf, WHITE, [p1, (p1[0] - 8 * ux + 5 * px, p1[1] - 8 * uy + 5 * py), (p1[0] - 8 * ux - 5 * px, p1[1] - 8 * uy - 5 * py)]
        )
        wt = self.f_sm.render(f"{int(round(wspd)):d} KT", True, WHITE)
        surf.blit(wt, wt.get_rect(midright=(x + w - 8, y + 38)))

    def _draw_corner_box(
        self,
        x: int,
        y: int,
        w: int,
        h: int,
        label_surf: pygame.Surface,
        value: str,
        val_color: tuple[int, int, int],
        val_font: pygame.font.Font | None = None,
    ) -> None:
        surf = self.canvas
        pygame.draw.rect(surf, DARK_PANEL, (x, y, w, h))
        pygame.draw.rect(surf, DIM_GRAY, (x, y, w, h), 1)
        surf.blit(label_surf, (x + 8, y + 5))
        vt = (val_font or self.f_lg).render(value, True, val_color)
        surf.blit(vt, vt.get_rect(midright=(x + w - 8, y + h - 18)))

    # ------------------------------------------------------------------
    # OVERLAYS
    # ------------------------------------------------------------------
    def _draw_no_data_overlay(self, page: str) -> None:
        surf = self.canvas
        if page == "pfd":
            rx, ry, rw, rh = 112, 82, 392, 356
            pygame.draw.line(surf, RED, (rx, ry), (rx + rw, ry + rh), 5)
            pygame.draw.line(surf, RED, (rx + rw, ry), (rx, ry + rh), 5)
        else:
            pygame.draw.line(surf, RED, (164, 100), (476, 412), 5)
            pygame.draw.line(surf, RED, (476, 100), (164, 412), 5)
        box = pygame.Rect(W // 2 - 150, H // 2 - 30, 300, 60)
        pygame.draw.rect(surf, BLACK, box)
        pygame.draw.rect(surf, RED, box, 3)
        surf.blit(self._lbl_no_data, self._lbl_no_data.get_rect(center=box.center))

    def _draw_menu_overlay(self, page: str) -> None:
        surf = self.canvas
        mw, mh = 560, 126
        mx, my = (W - mw) // 2, H - 178
        pygame.draw.rect(surf, DARK_PANEL, (mx, my, mw, mh))
        pygame.draw.rect(surf, CYAN, (mx, my, mw, mh), 2)
        surf.blit(self._lbl_menu_hdr, (mx + 14, my + 8))

        cols = 4
        bw = (mw - 24) // cols
        bh = 40
        for idx, m in enumerate(self.menu_items):
            row = idx // cols
            col_idx = idx % cols
            bx = mx + 12 + col_idx * bw
            by = my + 32 + row * 44
            active = idx == self.menu_idx
            is_cur_page = m == page.upper()
            pygame.draw.rect(surf, CYAN if active else BLACK, (bx + 3, by, bw - 6, bh))
            border_col = GREEN if (is_cur_page and not active) else CYAN
            pygame.draw.rect(surf, border_col, (bx + 3, by, bw - 6, bh), 2 if is_cur_page else 1)
            col = BLACK if active else (GREEN if is_cur_page else WHITE)
            label = m
            if m == "BRG1":
                label = f"B1:{self.brg1_mode}"
            elif m == "BRG2":
                label = f"B2:{self.brg2_mode}"
            t = self.f_sm.render(label, True, col)
            surf.blit(t, t.get_rect(center=(bx + bw // 2, by + bh // 2)))
