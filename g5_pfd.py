"""G5 primary flight display, drawn in native 640 x 480 instrument coordinates."""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

import pygame

from xplane_udp import G5State

W, H = 640, 480
CX, CY = 300, 252
PITCH_SCALE, IAS_SCALE, ALT_SCALE = 7.2, 6.2, 0.72
SKY_TOP, SKY_MID, SKY_HORIZ = (64, 92, 170), (82, 108, 179), (108, 132, 194)
GROUND_HORIZ, GROUND_MID, GROUND_BOT = (142, 88, 38), (128, 79, 32), (112, 68, 26)
WHITE, LIGHT_GRAY, MID_GRAY = (250, 252, 255), (195, 204, 216), (130, 140, 154)
BLACK = (0, 0, 0)
CYAN, MAGENTA, GREEN = (72, 224, 238), (232, 64, 228), (62, 214, 72)
YELLOW, YELLOW_SHADE = (255, 224, 0), (148, 132, 34)
RED, AMBER = (232, 38, 38), (255, 168, 0)
DARK_PANEL = (16, 20, 28)
TAPE_WASH = (10, 22, 56, 98)


def clamp(value, low, high):
    return max(low, min(value, high))


def heading(value):
    return f"{round(value) % 360 or 360:03d}°"


def panel(surface, rect, border=LIGHT_GRAY, width=2, radius=0, fill=BLACK):
    pygame.draw.rect(surface, fill, rect, border_radius=radius)
    pygame.draw.rect(surface, border, rect, width, border_radius=radius)


def polygon(surface, points, fill, border=BLACK, width=2):
    pygame.draw.polygon(surface, fill, points)
    pygame.draw.lines(surface, border, True, points, width)


def wash(size, color):
    surface = pygame.Surface(size)
    surface.fill(color[:3])
    surface.set_alpha(color[3])
    return surface


class Lettering:
    """Cache changing numeric strings as well as the fixed instrument legends."""

    def __init__(self):
        self.fonts = {
            size: pygame.font.SysFont("dejavusans,arial,sans", size, bold=True)
            for size in (16, 18, 20, 22, 24, 26, 30, 32, 34, 36, 38, 42)
        }
        self.fonts[13] = pygame.font.SysFont("liberationsansnarrow,arialnarrow,dejavusans", 13, bold=True)
        self.glyph = lru_cache(maxsize=2048)(self._render)

    def _render(self, text, size, color, max_width=None):
        glyph = self.fonts[size].render(text, True, color)
        if max_width is not None and glyph.get_width() > max_width:
            return pygame.transform.smoothscale(glyph, (max_width, glyph.get_height()))
        return glyph

    def put(self, surface, text, size, color, point, align="center"):
        glyph = self.glyph(text, size, color)
        rect = glyph.get_rect()
        setattr(rect, align, point)
        surface.blit(glyph, rect)


def bank_point(degrees, radius):
    angle = math.radians(degrees)
    return (round(CX + radius * math.sin(angle)), round(CY - radius * math.cos(angle)))


class PrimaryFlightDisplay:
    def __init__(self, canvas: pygame.Surface, lettering: Lettering, vspeeds: dict[str, Any]):
        self.canvas = canvas
        self.type = lettering
        self.vspeeds = vspeeds
        self.att_surf = pygame.Surface((W, H))
        self.ias_wash = wash((130, 332), TAPE_WASH)
        self.alt_wash = wash((172, 366), TAPE_WASH)
        self.hdg_wash = wash((338, 50), (14, 30, 78, 138))
        self.cdi_wash = wash((224, 30), (0, 0, 0, 150))
        self.glide_wash = wash((26, 216), (0, 0, 0, 150))
        self.ball = pygame.Surface((40, 40), pygame.SRCALPHA)
        pygame.draw.circle(self.ball, BLACK, (20, 20), 19)
        for radius in range(17, 0, -1):
            inset = (17 - radius) / 17
            shade = round(166 + 88 * inset)
            center = (20 - round(6 * inset), 20 - round(7 * inset))
            pygame.draw.circle(self.ball, (shade, shade, min(255, shade + 3)), center, radius)

        self.arc = [bank_point(d, 148) for d in range(-60, 61, 2)]
        self.bank_ticks = []
        for d in (-60, -45, -30, -20, -10, 10, 20, 30, 45, 60):
            length = 16 if abs(d) in (30, 60) else 10
            tick = [bank_point(d, 148), bank_point(d, 148 + length)]
            if abs(d) == 60:
                tick.append(bank_point(d + math.copysign(2, d), 148 + length))
            self.bank_ticks.append(tick)

        self.pitch_labels = {}
        for d in (10, 20, 30):
            label = lettering.glyph(str(d), 24, WHITE)
            shadow = lettering.glyph(str(d), 24, DARK_PANEL)
            face = pygame.Surface((label.get_width() + 2, label.get_height() + 2), pygame.SRCALPHA)
            face.blit(shadow, (2, 2))
            face.blit(label, (0, 0))
            self.pitch_labels[d] = face

        self.ias_rows = [lettering.glyph(str(n), 36, WHITE) for n in range(10)]
        self.alt_rows = [lettering.glyph(f"{n:02d}", 26, WHITE) for n in range(0, 100, 20)]
        self.heading_labels = [lettering.glyph(f"{n or 360:03d}", 20, WHITE) for n in range(0, 360, 10)]
        self.bugs = []
        # Some profiles specify two V-speeds at exactly the same tick.
        offsets = {}
        for bug in vspeeds.get("bugs", []):
            speed = bug["speed"]
            color = tuple(bug.get("color", CYAN))
            flag = pygame.Surface((29, 23), pygame.SRCALPHA)
            polygon(flag, [(1, 11), (9, 1), (27, 1), (27, 21), (9, 21)], BLACK, color)
            lettering.put(flag, bug["label"], 16, color, (18, 11))
            self.bugs.append((speed, offsets.get(speed, 0), flag))
            offsets[speed] = offsets.get(speed, 0) + 27

    def draw(self, state: G5State):
        self._horizon(state)
        self._bank(state)
        self._flight_director(state)
        self._aircraft()
        self._scales(state)
        self._slip_turn(state)
        self._airspeed(state)
        self._altitude(state)
        self._heading(state)
        self._scoreboard(state)

    def _horizon(self, s):
        pitch = clamp(s.pitch_deg, -90, 90) if s.connected else 0
        angle = math.radians(-s.roll_deg if s.connected else 0)
        cos, sin = math.cos(angle), math.sin(angle)

        def point(x, y):
            y += pitch * PITCH_SCALE
            return round(CX + x * cos - y * sin), round(CY + x * sin + y * cos)

        att = self.att_surf
        # Consecutive bands share endpoints even when the horizon is off screen.
        top = [point(-1200, -1200), point(1200, -1200)]
        for bottom, color in (
            (-170, SKY_TOP),
            (-110, (73, 100, 174)),
            (-65, SKY_MID),
            (-30, (95, 120, 187)),
            (0, SKY_HORIZ),
            (65, GROUND_HORIZ),
            (155, GROUND_MID),
            (1200, GROUND_BOT),
        ):
            edge = [point(-1200, bottom), point(1200, bottom)]
            pygame.draw.polygon(att, color, [*top, edge[1], edge[0]])
            top = edge
        pygame.draw.line(att, WHITE, point(-1200, 0), point(1200, 0), 4)
        att.set_clip((130, 130, 338, 242))
        for step in range(-12, 13):
            degrees = step * 2.5
            if step == 0 or abs(degrees - pitch) > 25:
                continue
            half, width = (60, 4) if step % 4 == 0 else (34, 3) if step % 2 == 0 else (18, 2)
            y = -degrees * PITCH_SCALE
            pygame.draw.line(att, WHITE, point(-half, y), point(half, y), width)
            label = self.pitch_labels.get(abs(degrees))
            if label:
                for x in (-half - 21, half + 21):
                    bounds = label.get_rect(center=point(x, y))
                    if att.get_clip().contains(bounds):
                        att.blit(label, bounds)
        att.set_clip(None)
        self.canvas.blit(att, (0, 0))

    def _bank(self, s):
        surf = self.canvas
        pygame.draw.lines(surf, WHITE, False, self.arc, 4)
        for tick in self.bank_ticks:
            pygame.draw.lines(surf, WHITE, False, tick, 4)
        pygame.draw.polygon(surf, WHITE, [(CX - 13, 81), (CX + 13, 81), (CX, 103)])
        roll = clamp(-s.roll_deg, -60, 60) if s.connected else 0
        tip = bank_point(roll, 145)
        base = bank_point(roll, 121)
        angle = math.radians(roll)
        dx, dy = 14 * math.cos(angle), 14 * math.sin(angle)
        pygame.draw.polygon(surf, WHITE, [tip, (base[0] - dx, base[1] - dy), (base[0] + dx, base[1] + dy)])

    def _flight_director(self, s):
        if not s.connected or s.fd_mode < 0.5:
            return
        y = CY - clamp(s.fd_pitch_deg - s.pitch_deg, -20, 20) * PITCH_SCALE
        angle = math.radians(clamp(s.fd_roll_deg - s.roll_deg, -35, 35))
        cos, sin = math.cos(angle), math.sin(angle)

        def point(dx, dy):
            return round(CX + dx * cos - dy * sin), round(y + dx * sin + dy * cos)

        for side in (-1, 1):
            nose = point(0, -3)
            outer = point(side * 114, 23)
            bottom = point(side * 114, 43)
            inner = point(side * 66, 43)
            pts = [nose, outer, bottom, inner]
            pygame.draw.polygon(self.canvas, MAGENTA, pts)
            pygame.draw.polygon(self.canvas, (147, 43, 142), [nose, bottom, inner])
            pygame.draw.lines(self.canvas, BLACK, True, pts, 3)

    def _aircraft(self):
        for side in (-1, 1):
            tip = (CX, CY)
            outer = (CX + side * 96, CY + 42)
            ridge = (CX + side * 64, CY + 42)
            inner = (CX + side * 40, CY + 42)
            pygame.draw.polygon(self.canvas, YELLOW, [tip, outer, inner])
            pygame.draw.polygon(self.canvas, YELLOW_SHADE, [tip, ridge, inner])
            pygame.draw.lines(self.canvas, BLACK, True, [tip, outer, inner], 3)
            polygon(
                self.canvas,
                [
                    (CX + side * 100, CY),
                    (CX + side * 107, CY - 6),
                    (CX + side * 136, CY - 6),
                    (CX + side * 136, CY + 6),
                    (CX + side * 107, CY + 6),
                ],
                YELLOW,
            )

    def _scales(self, s):
        if not s.connected:
            return
        surf = self.canvas
        color = MAGENTA if s.is_gps_source else GREEN
        if s.hsi_h_active >= 0.5:
            rect = surf.blit(self.cdi_wash, (CX - 112, 376))
            pygame.draw.rect(surf, LIGHT_GRAY, rect, 2)
            for dot in (-2, -1, 1, 2):
                pygame.draw.circle(surf, WHITE, (CX + dot * 40, 391), 6, 2)
            pygame.draw.line(surf, WHITE, (CX, 380), (CX, 402), 3)
            x = CX + round(clamp(s.hdef_dots, -2.5, 2.5) * 40)
            polygon(surf, [(x, 381), (x + 11, 401), (x - 11, 401)], color)
        if s.hsi_v_active >= 0.5:
            rect = surf.blit(self.glide_wash, (442, 144))
            pygame.draw.rect(surf, LIGHT_GRAY, rect, 2)
            panel(surf, (442, 144, 26, 26))
            self.type.put(surf, "V" if s.is_gps_source else "G", 20, color, (455, 157))
            for dot in (-2, -1, 1, 2):
                pygame.draw.circle(surf, WHITE, (455, CY + dot * 32), 6, 2)
            pygame.draw.line(surf, WHITE, (445, CY), (465, CY), 3)
            y = CY + round(clamp(s.vdef_dots, -2.5, 2.5) * 32)
            polygon(surf, [(455, y - 10), (465, y), (455, y + 10), (445, y)], color)

    def _slip_turn(self, s):
        surf = self.canvas
        x = CX + round(clamp(s.slip_deg * 8, -56, 56)) if s.connected else CX
        surf.blit(self.ball, (x - 20, 414))
        for side in (-1, 1):
            panel(surf, (CX + side * 22 - 3, 413, 6, 42), BLACK, fill=WHITE)
        pygame.draw.line(surf, DARK_PANEL, (CX - 84, 472), (CX + 84, 472), 3)
        if s.connected:
            delta = round(clamp(s.turn_rate_deg / 3 * 54, -84, 84))
            if delta:
                panel(surf, (min(CX, CX + delta), 462, abs(delta), 14), BLACK, fill=MAGENTA)
        for dx in (-54, 0, 54):
            pygame.draw.line(surf, WHITE, (CX + dx, 465), (CX + dx, 479), 2)

    def _heading(self, s):
        surf = self.canvas
        rect = surf.blit(self.hdg_wash, (130, 28))
        surf.set_clip(rect)
        hdg = s.heading_deg % 360 if s.connected else 0
        scale = 4.8
        center_tick = math.floor(hdg / 2.5)
        for tick in range(center_tick - 16, center_tick + 18):
            x = CX + round((tick * 2.5 - hdg) * scale)
            if tick % 4 == 0:
                label = self.heading_labels[tick // 4 % 36]
                bounds = label.get_rect(center=(x, 46))
                if bounds.right <= 248 or bounds.left >= 353:
                    surf.blit(label, bounds)
                height, width = 14, 3
            else:
                height, width = (9, 2) if tick % 2 == 0 else (4, 1)
            pygame.draw.line(surf, WHITE, (x, 77 - height), (x, 77), width)
        pygame.draw.line(surf, LIGHT_GRAY, (130, 76), (467, 76), 2)
        if s.connected:

            def bug_x(deg, margin):
                diff = (deg - hdg + 180) % 360 - 180
                return int(clamp(CX + round(diff * scale), 130 + margin, 467 - margin))

            x = bug_x(s.heading_bug_deg, 17)
            polygon(
                surf,
                [(x - 17, 77), (x - 17, 62), (x - 7, 62), (x, 69), (x + 7, 62), (x + 17, 62), (x + 17, 77)],
                CYAN,
            )
            x = bug_x(s.ground_track_mag_deg, 9)
            polygon(surf, [(x, 61), (x + 9, 69), (x, 77), (x - 9, 69)], MAGENTA)
        polygon(
            surf, [(248, 29), (352, 29), (352, 67), (308, 67), (CX, 75), (292, 67), (248, 67)], BLACK, WHITE
        )
        self.type.put(surf, heading(hdg) if s.connected else "---°", 32, WHITE, (CX, 48))
        surf.set_clip(None)

    def _scoreboard(self, s):
        surf = self.canvas
        surf.fill(BLACK, (0, 0, W, 28))
        pygame.draw.line(surf, MID_GRAY, (0, 26), (639, 26), 2)
        if not s.connected:
            return
        for x in (200, 348):
            pygame.draw.line(surf, LIGHT_GRAY, (x, 3), (x, 23), 2)
        lateral, color = "", GREEN
        if s.ap_nav_status >= 2:
            lateral = "GPS" if s.is_gps_source else "LOC"
        elif s.ap_hdg_status >= 2:
            lateral = "HDG"
        elif s.ap_nav_status >= 1:
            lateral, color = "NAV", WHITE
        elif s.fd_mode >= 1:
            lateral = "ROL"
        self.type.put(surf, lateral, 22, color, (139, 13))
        if s.fd_mode >= 2:
            self.type.put(surf, "AP", 22, GREEN, (244, 13))
        if s.fd_mode >= 1:
            self.type.put(surf, "FD", 22, GREEN, (302, 13))

        mode = ""
        if s.ap_gs_status >= 2:
            mode = "GP" if s.is_gps_source else "GS"
        elif s.ap_alt_status >= 2:
            mode = f"ALT   {s.altitude_bug_ft:.0f}"
        elif s.ap_vs_status >= 2:
            mode = "VS"
            target = getattr(s, "selected_vs_fpm", None)
            if target is not None:
                mode += f"   {target:+.0f}"
        elif s.fd_mode >= 1:
            mode = "PIT"
        self.type.put(surf, mode, 22, GREEN, (365, 13), "midleft")
        if s.ap_alt_status == 1:
            self.type.put(surf, f"ALTS {s.altitude_bug_ft:.0f}", 20, WHITE, (631, 13), "midright")

    def _data_box(self, rect, label, value, size, color=WHITE):
        panel(self.canvas, rect)
        x, y, w, h = rect
        self.type.put(self.canvas, label, 16, WHITE, (x + 7, y + h // 2), "midleft")
        self.type.put(self.canvas, value, size, color, (x + w - 7, y + h // 2), "midright")

    def _power(self, s):
        surf = self.canvas
        panel(surf, (0, 28, 130, 28))
        charge = getattr(s, "battery_percent", None)
        powered = s.bus_volts >= 11.5
        color = GREEN if powered else AMBER
        if not s.connected:
            value = "---"
            bars = 0
        elif charge is not None:
            value = f"{charge:.0f}%"
            bars = round(clamp(charge, 0, 100) / 25)
        else:
            # The live RREF stream measures bus voltage, not battery charge.
            value = f"{s.bus_volts:.1f}V"
            bars = 4 if powered else 1
        self.type.put(surf, value, 18, WHITE, (37, 42))
        pygame.draw.rect(surf, LIGHT_GRAY, (79, 34, 39, 16), 2)
        surf.fill(LIGHT_GRAY, (118, 38, 4, 8))
        for n in range(bars):
            surf.fill(color, (83 + n * 8, 37, 6, 10))

    def _airspeed(self, s):
        surf = self.canvas
        ias = max(0, s.ias_kts) if s.connected else 0

        def ordinate(kts):
            return CY - round((kts - ias) * IAS_SCALE)

        clip = surf.blit(self.ias_wash, (0, 86))
        surf.set_clip(clip)
        v = self.vspeeds
        for low, high, color, x, w in (
            (v["red_low_min"], v["red_low_max"], RED, 116, 14),
            (v["vs1"], v["vno"], GREEN, 116, 14),
            (v["vno"], v["vne"], YELLOW, 116, 14),
            (v["vne"], max(v["vne"], ias + 30), RED, 116, 14),
            (v["vso"], v["vfe"], WHITE, 110, 8),
        ):
            top, bottom = ordinate(high), ordinate(low)
            surf.fill(color, (x, top, w, bottom - top))
        for kts in range(max(0, (int(ias) // 5 - 6) * 5), int(ias) + 32, 5):
            y = ordinate(kts)
            if kts % 10 == 0:
                pygame.draw.line(surf, WHITE, (96, y), (113, y), 4)
                self.type.put(surf, str(kts), 32, WHITE, (92, y), "midright")
            else:
                pygame.draw.line(surf, WHITE, (103, y), (113, y), 2)
        if s.connected:
            end = int(clamp(ordinate(ias + 6 * s.ias_accel_kts_s), clip.top, clip.bottom))
            if end != CY:
                panel(surf, (112, min(end, CY), 6, abs(end - CY)), BLACK, 1, fill=MAGENTA)
        surf.set_clip(None)
        if s.connected:
            for speed, offset, flag in self.bugs:
                y = ordinate(speed)
                if clip.top <= y < clip.bottom:
                    surf.blit(flag, (130 + offset, y - 11))

        points = [
            (2, CY - 32),
            (68, CY - 32),
            (68, CY - 54),
            (108, CY - 54),
            (108, CY - 10),
            (118, CY),
            (108, CY + 10),
            (108, CY + 54),
            (68, CY + 54),
            (68, CY + 32),
            (2, CY + 32),
        ]
        polygon(surf, points, RED if s.connected and ias >= v["vne"] else BLACK, WHITE)
        if s.connected:
            self._drum(ias, 1, self.ias_rows, 38, (70, CY - 52, 37, 105), (4, CY - 30, 62, 61), 42)
        else:
            self.type.put(surf, "---", 42, WHITE, (54, CY))

        self._power(s)
        tas = s.tas_kts if s.tas_kts > 0 else ias
        self._data_box((0, 56, 130, 30), "TAS", f"{tas:.0f}" if s.connected else "---", 26)
        self._data_box(
            (0, 418, 130, 32), "GS", f"{s.groundspeed_kts:.0f}" if s.connected else "---", 26, MAGENTA
        )
        self._data_box((0, 450, 130, 30), "OAT", f"{s.oat_c:.0f}°C" if s.connected else "---", 22)

    def _drum(self, value, step, rows, spacing, drum_window, prefix_window, prefix_size):
        """Scroll the units continuously and engage the upper drum only on carry."""
        surf = self.canvas
        magnitude = abs(value) / step
        index = math.floor(magnitude)
        fraction = magnitude - index
        direction = -1 if value < 0 else 1
        drum = pygame.Rect(drum_window)
        surf.set_clip(drum)
        for offset in range(-2, 3):
            if index + offset < 0 and step == 1:
                continue
            row = rows[abs(index + offset) % len(rows)]
            y = CY + round(direction * (fraction - offset) * spacing)
            surf.blit(row, row.get_rect(center=(drum.centerx, y)))

        prefix = pygame.Rect(prefix_window)
        # One character row is visible in the leading window during a carry.
        window = prefix.inflate(0, 44 - prefix.height)
        surf.set_clip(window)
        upper, units = divmod(index, len(rows))
        carry = fraction if units == len(rows) - 1 else 0
        for offset in range(2 if carry else 1):
            number = upper + offset
            if step == 1 and number == 0:
                continue
            text = str(number)
            if value < 0:
                text = f"-{number}" if number else "-"
            y = CY + round(direction * (carry - offset) * 44)
            glyph = self.type.glyph(text, prefix_size, WHITE)
            if glyph.get_width() > prefix.width:
                glyph = self.type.glyph(text, 30, WHITE)
            surf.blit(glyph, glyph.get_rect(midright=(prefix.right, y)))
        surf.set_clip(None)

    def _altitude(self, s):
        surf = self.canvas
        alt = s.altitude_ft if s.connected else 0

        def ordinate(ft):
            return CY - round((ft - alt) * ALT_SCALE)

        surf.blit(self.alt_wash, (468, 68))
        surf.set_clip((468, 68, 126, 366))
        pygame.draw.line(surf, LIGHT_GRAY, (468, 68), (468, 433), 2)
        readout = None
        if s.connected and abs(s.vsi_fpm) >= 100:
            readout = pygame.Rect(554, 68 if s.vsi_fpm > 0 else 398, 86, 36)
        base = math.floor(alt / 20) * 20
        for feet in range(base - 280, base + 301, 20):
            y = ordinate(feet)
            if feet % 100 == 0:
                pygame.draw.line(surf, WHITE, (469, y), (484, y), 3)
                if readout and readout.top - 18 <= y < readout.bottom + 18:
                    # Fit the whole altitude between the major tick and the VSI box.
                    label = self.type.glyph(str(feet), 20, WHITE, 64)
                    bounds = label.get_rect(midright=(550, y))
                    if surf.get_clip().contains(bounds):
                        surf.blit(label, bounds)
                    continue
                digits = str(abs(feet))
                lead = ("-" if feet < 0 else "") + digits[:-3]
                tail = self.type.glyph(digits[-3:], 24, WHITE)
                surf.blit(tail, tail.get_rect(midright=(591, y + 1)))
                if lead:
                    self.type.put(surf, lead, 30, WHITE, (591 - tail.get_width(), y), "midright")
            else:
                pygame.draw.line(surf, WHITE, (469, y), (477, y), 2)
        surf.set_clip(None)
        self._vsi(s, readout)
        points = [
            (470, CY),
            (486, CY - 15),
            (486, CY - 30),
            (570, CY - 30),
            (570, CY - 50),
            (624, CY - 50),
            (624, CY + 50),
            (570, CY + 50),
            (570, CY + 30),
            (486, CY + 30),
            (486, CY + 15),
        ]
        polygon(surf, points, BLACK, WHITE)
        if s.connected:
            self._drum(alt, 20, self.alt_rows, 34, (572, CY - 48, 51, 97), (488, CY - 28, 80, 57), 38)
            y = int(clamp(ordinate(s.altitude_bug_ft), 93, 408))
            self._alt_bug(468, y, 19, 25)
        else:
            self.type.put(surf, "----", 38, WHITE, (533, CY))
        panel(surf, (468, 28, 172, 40))
        self._alt_bug(475, 48, 14, 13)
        self.type.put(
            surf, f"{s.altitude_bug_ft:.0f}" if s.connected else "----", 34, CYAN, (631, 48), "midright"
        )
        panel(surf, (468, 434, 172, 46), CYAN, 4)
        self.type.put(surf, f"{s.baro_inhg:.2f}" if s.connected else "--.--", 34, CYAN, (554, 457))

    def _alt_bug(self, x, y, width, half):
        polygon(
            self.canvas,
            [
                (x, y - half),
                (x + width, y - half),
                (x + width, y - 8),
                (x + width // 2, y),
                (x + width, y + 8),
                (x + width, y + half),
                (x, y + half),
            ],
            CYAN,
        )

    def _vsi(self, s, readout):
        surf = self.canvas
        scale = 0.148
        pygame.draw.line(surf, MID_GRAY, (594, 68), (594, 433))
        for sign in (-1, 1):
            for rate in (100, 250, 500, 1000):
                y = CY + sign * round(rate * scale)
                length, weight = (11, 3) if rate >= 500 else (6, 2)
                pygame.draw.line(surf, WHITE, (639 - length, y), (639, y), weight)
                if rate >= 500:
                    label = self.type.glyph(str(rate // 100), 18, WHITE)
                    bounds = label.get_rect(midright=(625, y))
                    if readout is None or not readout.colliderect(bounds):
                        surf.blit(label, bounds)
        if not s.connected:
            return
        y = CY - round(clamp(s.vsi_fpm * scale, -173, 173))
        if y != CY:
            panel(surf, (629, min(y, CY), 10, abs(y - CY)), BLACK, 1, fill=MAGENTA)
        polygon(surf, [(625, y), (636, y - 8), (636, y + 8)], WHITE)
        if readout:
            panel(surf, readout)
            label = self.type.glyph(f"{s.vsi_fpm:+.0f}", 20, CYAN, readout.width - 8)
            surf.blit(label, label.get_rect(center=readout.center))
