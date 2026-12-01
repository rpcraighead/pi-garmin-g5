"""Headless pixel and public-API tests for the G5 simulator display."""

import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

# The simulator consists of top-level modules and has no installable package.
PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from g5_hsi import _fonts, draw_hsi
from g5_renderer import G5Renderer, H, W
from xplane_udp import DemoFlightSource, G5State


PAGES = ("pfd", "hsi")
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
CYAN = (72, 224, 238)
MAGENTA = (232, 64, 228)
GREEN = (62, 214, 72)
GRAY = (185, 192, 204)
HSI_DEMO_RECT = (150, 6, 72, 24)


@pytest.fixture(scope="module", autouse=True)
def pygame_session():
    pygame.init()
    try:
        pygame.display.set_mode((640, 480))
        yield
    finally:
        pygame.quit()


@pytest.fixture(scope="module")
def vspeeds():
    config = PROJECT / "config.json"
    return json.loads(config.read_text(encoding="utf-8"))["vspeeds"]


@pytest.fixture
def renderer(vspeeds):
    return G5Renderer(vspeeds)


@pytest.fixture
def panel():
    # This object exposes only the contract between the page and its host.
    return SimpleNamespace(canvas=pygame.Surface((640, 480)), show_knob_badge=False,
                           menu_open=False, brg1_mode="OFF", brg2_mode="OFF",
                           active_knob_mode=lambda: "BARO")


@pytest.fixture
def north():
    return G5State(connected=True, heading_deg=0, obs_deg=0, heading_bug_deg=90,
                   ground_track_mag=270, hsi_h_active=1, hdef_dots=1,
                   hsi_v_active=1, vdef_dots=1, to_from=1)


def pixels(surface, rect=None):
    area = surface.subsurface(rect) if rect else surface
    return pygame.image.tobytes(area, "RGB")


def count(surface, rect, rgb, tolerance=(1, 1, 1)):
    return pygame.mask.from_threshold(surface.subsurface(rect), rgb, tolerance).count()


def test_public_controls(renderer):
    assert (W, H) == (640, 480)
    assert renderer.active_knob_mode() == "BARO"
    for page, next_page in (("pfd", "hsi"), ("hsi", "pfd")):
        renderer.open_menu(page)
        assert renderer.menu_open
        assert renderer.confirm_menu(page) == next_page
        assert not renderer.menu_open

    renderer.open_menu("pfd")  # HSI initially selected
    renderer.step_menu(2)
    assert renderer.confirm_menu("pfd") == "pfd"
    assert renderer.active_knob_mode() == "HDG"


@pytest.mark.parametrize(("attr", "step", "modes"), [
    ("brg1_mode", 5, ("NAV1", "GPS", "OFF")),
    ("brg2_mode", 6, ("NAV2", "GPS", "OFF")),
])
def test_bearing_menu_cycles(renderer, attr, step, modes):
    start = getattr(renderer, attr)
    sequence = []
    for _ in modes:
        renderer.open_menu("pfd")
        renderer.step_menu(step)
        assert renderer.confirm_menu("pfd") == "pfd"
        sequence.append(getattr(renderer, attr))
    assert sequence[-1] == start
    assert set(sequence) == set(modes)


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("preset", ["cruise", "bank", "vloc", "nodata", None],
                         ids=["cruise", "bank", "vloc", "nodata", "animated"])
def test_page_frames(renderer, page, preset):
    state = DemoFlightSource(preset).snapshot()
    frame = renderer.draw(state, page=page)
    assert frame.get_size() == (640, 480)
    corner_color = frame.get_at((0, 0))
    uniform = pygame.mask.from_threshold(frame, corner_color, (1, 1, 1)).count()
    assert W * H - uniform > 5000
    before = pixels(frame)
    renderer.open_menu(page)
    frame = renderer.draw(state, page=page, demo_banner=True, fps=25.0)
    assert pixels(frame) != before


def test_pages_are_distinct(renderer):
    state = DemoFlightSource("bank").snapshot()
    pfd = pixels(renderer.draw(state, page="pfd"))
    assert pixels(renderer.draw(state, page="hsi")) != pfd


@pytest.mark.parametrize("page", PAGES)
def test_overlays_change_their_own_regions(renderer, page):
    state = DemoFlightSource("bank").snapshot()
    base = renderer.draw(state, page=page).copy()
    badge = HSI_DEMO_RECT if page == "hsi" else (400, 448, 68, 32)
    frame = renderer.draw(state, page=page, demo_banner=True)
    assert pixels(frame, badge) != pixels(base, badge)
    fps_box = (380, 4, 86, 22) if page == "hsi" else (4, 4, 88, 22)
    frame = renderer.draw(state, page=page, fps=25.0)
    assert pixels(frame, fps_box) != pixels(base, fps_box)
    renderer.open_menu(page)
    frame = renderer.draw(state, page=page)
    assert pixels(frame, (150, 350, 340, 75)) != pixels(base, (150, 350, 340, 75))


@pytest.mark.parametrize("page", PAGES)
def test_no_data_warning(renderer, page):
    frame = renderer.draw(DemoFlightSource("nodata").snapshot(), page=page)
    assert count(frame, (150, 185, 340, 110), (230, 40, 40), (26, 41, 41)) > 400


def test_disconnected_pfd_scoreboard_is_blank(renderer):
    frame = renderer.draw(DemoFlightSource("nodata").snapshot(), page="pfd")
    scoreboard = pygame.Rect(190, 2, 170, 24)  # Interior above the horizontal border.
    assert count(frame, scoreboard, BLACK) == scoreboard.width * scoreboard.height


@pytest.mark.parametrize(("page", "readout"), [
    ("pfd", (488, 230, 80, 44)),  # Altimeter prefix window carries the sign.
    ("hsi", (561, 57, 74, 32)),
])
def test_negative_altitude(renderer, north, page, readout):
    above = renderer.draw(replace(north, altitude_ft=20.0), page=page)
    positive = pixels(above, readout)
    below = renderer.draw(replace(north, altitude_ft=-20.0), page=page)
    assert below.get_size() == (W, H)
    assert pixels(below, readout) != positive


def test_pfd_menu_hides_knob_and_demo_badges(renderer, north):
    renderer.show_knob_badge = True
    knob = (134, 453, 80, 20)
    demo = (404, 453, 62, 20)
    amber = (255, 168, 0)
    frame = renderer.draw(north, page="pfd", demo_banner=True)
    assert count(frame, knob, CYAN) > 30
    assert count(frame, demo, amber) > 30
    renderer.open_menu("pfd")
    frame = renderer.draw(north, page="pfd", demo_banner=True)
    assert count(frame, knob, CYAN) == 0
    assert count(frame, demo, amber) == 0


def test_pfd_glideslope_leaves_right_wing_visible(renderer, north):
    yellow = (255, 224, 0)
    wing = (390, 242, 78, 22)
    scale = (442, 144, 26, 216)
    inactive = renderer.draw(replace(north, hsi_v_active=0), page="pfd")
    wing_pixels = count(inactive, wing, yellow)
    assert wing_pixels > 50
    active = renderer.draw(replace(north, hsi_v_active=1.0), page="pfd")
    assert count(active, scale, MAGENTA) > 30
    assert count(active, scale, yellow) == 0
    assert count(active, wing, yellow) == wing_pixels


def test_vne_readout_turns_red_at_limit(renderer, vspeeds):
    state = DemoFlightSource("cruise").snapshot()
    readout = (5, 225, 82, 45)  # Excludes the red V-speed tape.
    for delta in (-1, 0, 1):
        frame = renderer.draw(replace(state, ias_kts=vspeeds["vne"] + delta), page="pfd")
        red = count(frame, readout, (230, 40, 40), (26, 41, 41))
        assert (red > 300) == (delta >= 0)


def test_pfd_selected_bugs_follow_dials(renderer):
    state = DemoFlightSource("cruise").snapshot()
    # Moving both bugs swaps which half of each tape contains the cyan pointer.
    regions = [(135, 55, 138, 27), (345, 55, 118, 27),
               (465, 100, 83, 115), (465, 285, 83, 126)]
    for sign in (-1, 1):
        selected = replace(state, heading_bug_deg=state.heading_deg + sign * 20,
                           altitude_bug_ft=state.altitude_ft + sign * 140)
        frame = renderer.draw(selected, page="pfd")
        left, right, above, below = [
            count(frame, rect, (42, 224, 244), (44, 27, 18)) for rect in regions
        ]
        assert (left > 30, right > 30) == (sign < 0, sign > 0)
        assert (above > 30, below > 30) == (sign > 0, sign < 0)


@pytest.mark.parametrize(("source", "color"), [(2, MAGENTA), (0, GREEN), (1, GREEN)])
def test_hsi_source_colors_through_public_renderer(renderer, north, source, color):
    frame = renderer.draw(replace(north, hsi_source=source), page="hsi")
    assert frame.get_at((320, 391))[:3] == color  # Course tail
    assert frame.get_at((358, 195))[:3] == color  # One dot right
    assert frame.get_at((613, 293))[:3] == color  # One dot down
    assert frame.get_at((530, 244))[:3] == CYAN   # Selected heading bug


def test_hsi_fixed_and_rotating_symbols(panel, north, monkeypatch):
    draw_hsi(panel, north)
    surf = panel.canvas
    assert surf.get_at((10, 160))[:3] == BLACK
    assert surf.get_at((320, 201))[:3] == MAGENTA  # TO
    assert surf.get_at((320, 258))[:3] == WHITE    # Airplane over needle
    assert surf.get_at((320, 80))[:3] == (245, 130, 32)
    assert surf.get_at((120, 258))[:3] == MAGENTA  # Track points west
    assert surf.get_at((320, 377))[:3] == GRAY
    assert surf.get_at((96, 258))[:3] == WHITE
    assert surf.get_at((396, 258))[:3] == BLACK   # Hollow CDI dot
    assert surf.get_at((396, 252))[:3] == WHITE

    def unexpected_font_lookup(*args, **kwargs):
        pytest.fail("HSI rebuilt a system font on a subsequent draw")

    monkeypatch.setattr(pygame.font, "SysFont", unexpected_font_lookup)
    reverse = replace(north, to_from=2, hdef_dots=-1, hsi_v_active=0)
    draw_hsi(panel, reverse)
    assert surf.get_at((320, 315))[:3] == MAGENTA  # FROM
    assert surf.get_at((282, 303))[:3] == MAGENTA  # One dot left
    assert surf.get_at((613, 293))[:3] == BLACK
    draw_hsi(panel, replace(reverse, hsi_h_active=0, to_from=0))
    assert surf.get_at((282, 303))[:3] == BLACK
    assert surf.get_at((320, 315))[:3] == BLACK


def test_compass_labels_remain_upright(panel, north):
    state = replace(north, obs_deg=90, ground_track_mag=225, to_from=0)
    draw_hsi(panel, state)
    upright_n = pixels(panel.canvas, (302, 93, 36, 25))
    assert count(panel.canvas, (302, 93, 36, 25), WHITE) > 60
    draw_hsi(panel, replace(state, heading_deg=180))
    assert pixels(panel.canvas, (302, 405, 36, 25)) == upright_n


def test_bearing_shafts_and_boxes(panel, north):
    state = replace(north, heading_deg=90, obs_deg=90, ground_track_mag=90,
                    nav1_rel_brg_deg=90, nav2_rel_brg_deg=270, gps_rel_brg_deg=135)
    panel.brg1_mode, panel.brg2_mode = "NAV1", "NAV2"
    draw_hsi(panel, state)
    surf = panel.canvas
    assert surf.get_at((470, 258))[:3] == CYAN
    assert surf.get_at((170, 252))[:3] == CYAN
    assert surf.get_at((170, 264))[:3] == CYAN
    for rect in ((5, 392, 107, 30), (530, 392, 100, 30)):
        assert count(surf, rect, CYAN) > 30
    panel.brg1_mode = "OFF"
    draw_hsi(panel, state)
    assert surf.get_at((170, 258))[:3] != CYAN
    panel.brg2_mode = "GPS"
    draw_hsi(panel, state)
    assert count(surf, (5, 392, 107, 30), CYAN) == 0
    assert surf.get_at((170, 252))[:3] != CYAN
    assert surf.get_at((422, 368))[:3] == CYAN
    assert surf.get_at((470, 258))[:3] != CYAN


def test_hsi_knob_badge(panel, north):
    knob = (2, 326, 118, 30)
    draw_hsi(panel, north)
    assert count(panel.canvas, knob, CYAN) == 0
    for panel.show_knob_badge, panel.menu_open in ((True, False), (False, True)):
        draw_hsi(panel, north)
        assert count(panel.canvas, knob, CYAN) > 50


def test_hsi_demo_badge_changes_only_its_box(panel, north):
    draw_hsi(panel, north)
    baseline = panel.canvas.copy()
    draw_hsi(panel, north, demo_banner=True)
    assert count(panel.canvas, HSI_DEMO_RECT, (255, 180, 44)) > 50
    # Restoring just the badge area must restore every pixel, including the rose.
    panel.canvas.blit(baseline, HSI_DEMO_RECT, HSI_DEMO_RECT)
    assert pixels(panel.canvas) == pixels(baseline)


def test_hsi_vloc_label_preserves_deflected_cdi(panel, north):
    state = replace(north, hsi_source=0, hdef_dots=-1.5)
    assert state.nav_source_label == "VLOC1"
    draw_hsi(panel, state)
    # At 38 px per dot the north-up bar runs through the label at x=263.
    assert count(panel.canvas, (261, 183, 5, 46), GREEN) == 5 * 46
    assert count(panel.canvas, (216, 190, 39, 32), GREEN) > 20


def test_hsi_reuses_text_surfaces_on_repeated_frames(panel, north):
    # A wide altitude exercises the scaled text path as well as ordinary glyphs.
    state = replace(north, altitude_ft=123456.0)
    draw_hsi(panel, state, demo_banner=True)
    warm = _fonts().glyph.cache_info()
    draw_hsi(panel, state, demo_banner=True)
    repeated = _fonts().glyph.cache_info()
    assert repeated.maxsize == 512
    assert repeated.misses == warm.misses
    assert repeated.hits > warm.hits


@pytest.mark.parametrize("preset", ["cruise", "bank", "vloc", "nodata", None])
def test_standalone_hsi_snapshots(panel, preset):
    state = DemoFlightSource(preset).snapshot()
    draw_hsi(panel, state)
    surf = panel.canvas
    color = MAGENTA if state.is_gps_source else GREEN
    assert count(surf, (8, 433, 133, 41), color) > 50
    assert surf.get_at((320, 258))[:3] == WHITE
    vertical = count(surf, (600, 140, 26, 224), color)
    assert (vertical > 30) == (state.connected and state.hsi_v_active >= 0.5)


def test_wind_arrow_rotates_with_heading_and_hides_when_calm(panel, north):
    state = replace(north, wind_speed_ms=6, wind_dir_true_deg=0)
    draw_hsi(panel, state)
    arrow = (6, 6, 51, 56)
    text = (60, 6, 74, 56)
    north_arrow = pixels(panel.canvas, arrow)
    north_wind = pixels(panel.canvas, text)
    draw_hsi(panel, replace(state, heading_deg=90))
    assert pixels(panel.canvas, arrow) != north_arrow
    assert pixels(panel.canvas, text) == north_wind
    draw_hsi(panel, replace(state, wind_speed_ms=0.5))
    assert count(panel.canvas, (8, 8, 31, 52), WHITE) == 0
    assert pixels(panel.canvas, text) != north_wind


def test_thirty_animated_frames(renderer):
    source = DemoFlightSource()
    start = time.monotonic()
    for i in range(30):
        frame = renderer.draw(source.snapshot(now_s=start + i * 2.5), page=PAGES[i % 2])
        assert frame.get_size() == (W, H)
