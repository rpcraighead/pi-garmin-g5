"""Garmin G5 heading-up horizontal situation indicator on the 640 × 480 canvas."""

from __future__ import annotations

import math
from functools import lru_cache

import pygame

from xplane_udp import G5State


CENTER = (320, 258)
RADIUS = 200
INNER = 120
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
LIGHT_GRAY = (185, 192, 204)
DARK = (17, 19, 22)
CYAN = (72, 224, 238)
MAGENTA = (232, 64, 228)
GREEN = (62, 214, 72)
ORANGE = (245, 130, 32)
AMBER = (255, 180, 44)


class _Fonts:
    def __init__(self):
        self.fonts = {
            size: pygame.font.SysFont("dejavusanscondensed,dejavusans,arial", size, bold=True)
            for size in (14, 16, 20, 22, 24, 28, 30, 32, 34)
        }
        cardinal = {0: "N", 90: "E", 180: "S", 270: "W"}
        self.labels = {
            deg: self.fonts[32].render(cardinal.get(deg, str(deg // 10)), True, WHITE)
            for deg in range(0, 360, 30)
        }

    @lru_cache(maxsize=512)
    def glyph(self, value, size, color, width):
        glyph = self.fonts[size].render(value, True, color)
        if width is not None and glyph.get_width() > width:
            glyph = pygame.transform.smoothscale(glyph, (width, glyph.get_height()))
        return glyph

    def text(self, surf, value, size, color, center, *, width=None):
        glyph = self.glyph(value, size, color, width)
        surf.blit(glyph, glyph.get_rect(center=center))


@lru_cache(maxsize=1)
def _fonts():
    # Font objects must be discarded before SDL_ttf shuts down.
    pygame.register_quit(_fonts.cache_clear)
    pygame.register_quit(_Fonts.glyph.cache_clear)
    return _Fonts()


class _Axis:
    """Project distances forward and right of a clockwise compass bearing."""

    def __init__(self, bearing, center=CENTER):
        radians = math.radians(bearing)
        self.s, self.c = math.sin(radians), math.cos(radians)
        self.x, self.y = center

    def point(self, forward, right=0):
        return (round(self.x + forward * self.s + right * self.c),
                round(self.y - forward * self.c + right * self.s))

    def points(self, coords):
        return [self.point(forward, right) for forward, right in coords]


def _polygon(surf, color, points, border=BLACK):
    pygame.draw.polygon(surf, color, points)
    pygame.draw.polygon(surf, border, points, 2)


def _box(surf, rect, *, fill=BLACK, border=LIGHT_GRAY, width=2, radius=0):
    pygame.draw.rect(surf, fill, rect, border_radius=radius)
    pygame.draw.rect(surf, border, rect, width, border_radius=radius)


def _degrees(value):
    return f"{round(value) % 360 or 360:03d}°"


def _rose(surf, heading, labels):
    pygame.draw.circle(surf, LIGHT_GRAY, CENTER, INNER, 3)
    for deg in (45, 90, 135, 225, 270, 315):
        axis = _Axis(deg)
        pygame.draw.line(surf, WHITE, axis.point(212), axis.point(230), 4)
    for deg in range(0, 360, 5):
        axis = _Axis(deg - heading)
        if deg % 30 == 0:
            length, width, color = 24, 5, WHITE
            label = labels[deg]
            surf.blit(label, label.get_rect(center=axis.point(RADIUS - 44)))
        elif deg % 10 == 0:
            length, width, color = 20, 3, WHITE
        else:
            length, width, color = 11, 2, LIGHT_GRAY
        pygame.draw.line(surf, color, axis.point(RADIUS - length), axis.point(RADIUS), width)


def _track(surf, bearing):
    axis = _Axis(bearing)
    for r in range(0, RADIUS, 16):
        pygame.draw.line(surf, LIGHT_GRAY, axis.point(r), axis.point(r + 7), 3)
    _polygon(surf, MAGENTA, axis.points([(RADIUS + 9, 0), (RADIUS, 9),
                                         (RADIUS - 9, 0), (RADIUS, -9)]))


def _heading_bug(surf, bearing):
    axis = _Axis(bearing)
    _polygon(surf, CYAN, axis.points([(198, -22), (218, -22), (218, -10), (207, 0),
                                      (218, 10), (218, 22), (198, 22)]))


def _bearing_pointer(surf, bearing, double):
    axis = _Axis(bearing)
    outer = RADIUS - 8
    segments = []
    for offset in ((-5.5, 5.5) if double else (0,)):
        head_join = outer - 9 if double else outer
        segments.append([axis.point(INNER, offset), axis.point(head_join, offset)])
        segments.append([axis.point(-INNER, offset), axis.point(-outer, offset)])
    for tip in ((outer, outer - 13) if double else (outer,)):
        segments.append(axis.points([(tip - 19, -12), (tip, 0), (tip - 19, 12)]))
    width = 3 if double else 5
    for color, stroke in ((BLACK, width + 4), (CYAN, width)):
        for segment in segments:
            pygame.draw.lines(surf, color, False, segment, stroke)


def _course(surf, state, heading, color):
    axis = _Axis(state.obs_deg - heading)
    tip = RADIUS - 14
    base = tip - 42
    _polygon(surf, color, axis.points([(INNER, -6), (base, -6), (base, -20),
                                       (tip, 0), (base, 20), (base, 6), (INNER, 6)]))
    _polygon(surf, color, axis.points([(-INNER, -6), (10 - RADIUS, -6),
                                       (10 - RADIUS, 6), (-INNER, 6)]))
    for offset in (-76, -38, 38, 76):
        dot = axis.point(0, offset)
        pygame.draw.circle(surf, BLACK, dot, 8)
        pygame.draw.circle(surf, WHITE, dot, 8, 3)
    if state.hsi_h_active >= 0.5:
        offset = 38 * max(-2.5, min(2.5, state.hdef_dots))
        # As the bar moves off center, keep its four corners inside the ring.
        half = min(104, math.sqrt((INNER - 3) ** 2 - (abs(offset) + 6) ** 2))
        _polygon(surf, color, axis.points([(half, offset - 6), (half, offset + 6),
                                           (-half, offset + 6), (-half, offset - 6)]))
    flag = round(state.to_from)
    if flag in (1, 2):
        sign = 1 if flag == 1 else -1
        _polygon(surf, color, axis.points([(sign * 74, 0), (sign * 38, -17),
                                           (sign * 38, 17)]))


def _aircraft(surf):
    points = [(0, -32), (5, -25), (6, -10), (28, 5), (28, 13), (5, 5),
              (4, 19), (14, 27), (14, 32), (0, 27), (-14, 32), (-14, 27),
              (-4, 19), (-5, 5), (-28, 13), (-28, 5), (-6, -10), (-5, -25)]
    _polygon(surf, WHITE, [(CENTER[0] + x, CENTER[1] + y) for x, y in points])


def _vertical_scale(surf, state, color, font):
    x, middle, spacing = 613, 253, 40
    _box(surf, (598, 112, 30, 254), fill=DARK)
    _box(surf, (598, 112, 30, 28))
    font.text(surf, "V" if state.is_gps_source else "G", 22, color, (x, 126))
    for dot in (-2, -1, 1, 2):
        pygame.draw.circle(surf, WHITE, (x, middle + dot * spacing), 7, 2)
    pygame.draw.line(surf, WHITE, (600, middle), (625, middle), 3)
    y = middle + round(max(-2.5, min(2.5, state.vdef_dots)) * spacing)
    _polygon(surf, color, [(x, y - 11), (x + 11, y), (x, y + 11), (x - 11, y)])


def _wind(surf, state, heading, font):
    _box(surf, (2, 2, 140, 64))
    if not state.connected or state.wind_speed_kts < 2:
        font.text(surf, "CALM" if state.connected else "---", 20, WHITE, (72, 34))
        return
    axis = _Axis(state.wind_dir_mag_deg + 180 - heading, (32, 34))
    arrow = [(-17, -4), (2, -4), (2, -11), (17, 0), (2, 11), (2, 4), (-17, 4)]
    pygame.draw.polygon(surf, WHITE, axis.points(arrow))
    font.text(surf, f"{state.wind_speed_kts:.0f} KT", 20, WHITE, (95, 21), width=85)
    font.text(surf, _degrees(state.wind_dir_mag_deg), 20, WHITE, (95, 47))


def _bearing_box(surf, mode, double, font):
    if double:
        # Leave the bottom of the vertical deviation scale visible in the upper corner.
        corners = [(520, 398), (544, 362), (593, 362), (599, 368),
                   (638, 368), (638, 428), (520, 428)]
        axis = _Axis(270, (586, 380))
        center = (580, 408)
    else:
        corners = [(2, 362), (94, 362), (118, 398), (118, 428), (2, 428)]
        axis = _Axis(90, (54, 380))
        center = (55, 408)
    _polygon(surf, BLACK, corners, LIGHT_GRAY)
    for offset in ((-3, 3) if double else (0,)):
        pygame.draw.line(surf, CYAN, axis.point(-18, offset), axis.point(8, offset), 3)
    for tip in ((17, 9) if double else (17,)):
        pygame.draw.lines(surf, CYAN, False, axis.points([(tip - 9, -7), (tip, 0),
                                                          (tip - 9, 7)]), 3)
    font.text(surf, mode, 22, CYAN, center)


def _data_boxes(surf, state, heading, color, font):
    _wind(surf, state, heading, font)
    _box(surf, (472, 2, 166, 48))
    font.text(surf, "DIST", 16, WHITE, (498, 26))
    distance = f"{state.active_dist_nm:.1f}" if state.connected and state.active_dist_nm > 0.05 else "--.-"
    font.text(surf, distance, 28, color, (569, 26), width=88)
    font.text(surf, "n", 14, color, (624, 18))
    font.text(surf, "m", 14, color, (624, 32))

    _box(surf, (2, 70, 114, 38))
    font.text(surf, "GS", 16, WHITE, (22, 89))
    speed = f"{state.groundspeed_kts:.0f} KT" if state.connected else "--- KT"
    font.text(surf, speed, 20, WHITE, (74, 89), width=73)
    _box(surf, (518, 54, 120, 38))
    font.text(surf, "ALT", 16, WHITE, (541, 73))
    altitude = f"{state.altitude_ft:.0f}" if state.connected else "-----"
    font.text(surf, altitude, 20, WHITE, (596, 73), width=69)

    _box(surf, (2, 428, 144, 50))
    font.text(surf, "DTK" if state.is_gps_source else "CRS", 16, WHITE, (27, 453))
    course = _degrees(state.obs_deg) if state.connected else "---°"
    font.text(surf, course, 30, color, (96, 453), width=89)
    _box(surf, (492, 428, 146, 50), border=CYAN, width=4)
    pygame.draw.polygon(surf, CYAN, [(503, 440), (517, 440), (517, 445),
                                     (510, 453), (517, 461), (517, 466), (503, 466)])
    selected = _degrees(state.heading_bug_deg) if state.connected else "---°"
    font.text(surf, selected, 30, CYAN, (577, 453), width=104)


def draw_hsi(renderer, state: G5State, demo_banner: bool = False) -> None:
    surf = renderer.canvas
    font = _fonts()
    heading = state.heading_deg if state.connected else 0
    color = MAGENTA if state.is_gps_source else GREEN
    surf.fill(BLACK)
    _rose(surf, heading, font.labels)
    if state.connected:
        _track(surf, state.ground_track_mag_deg - heading)
        bearings = {"GPS": state.gps_rel_brg_deg, "NAV1": state.nav1_rel_brg_deg,
                    "NAV2": state.nav2_rel_brg_deg}
        for double, mode in enumerate((renderer.brg1_mode, renderer.brg2_mode)):
            if mode in bearings:
                _bearing_pointer(surf, bearings[mode], double)
        _course(surf, state, heading, color)
        font.text(surf, state.nav_source_label, 24, color, (CENTER[0] - 62, CENTER[1] - 52))
        _heading_bug(surf, state.heading_bug_deg - heading)
        if state.hsi_v_active >= 0.5:
            _vertical_scale(surf, state, color, font)
    _aircraft(surf)
    pygame.draw.line(surf, ORANGE, (320, 46), (320, 92), 4)
    _polygon(surf, BLACK, [(264, 2), (376, 2), (376, 43), (329, 43),
                           (320, 47), (311, 43), (264, 43)], LIGHT_GRAY)
    font.text(surf, _degrees(heading) if state.connected else "---°", 34, WHITE, (320, 21))
    _data_boxes(surf, state, heading, color, font)
    if renderer.brg1_mode != "OFF":
        _bearing_box(surf, renderer.brg1_mode, False, font)
    if renderer.brg2_mode != "OFF":
        _bearing_box(surf, renderer.brg2_mode, True, font)
    if renderer.show_knob_badge or renderer.menu_open:
        _box(surf, (2, 326, 118, 30), fill=DARK, border=CYAN, radius=8)
        font.text(surf, f"KNOB: {renderer.active_knob_mode()}", 16, CYAN, (61, 341), width=106)
    if demo_banner:
        badge = pygame.Rect(150, 6, 72, 24)
        _box(surf, badge, fill=DARK, border=AMBER, radius=8)
        font.text(surf, "DEMO", 16, AMBER, badge.center)
