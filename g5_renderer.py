"""Garmin G5 page selection, PFD/HSI rendering and shared instrument overlays."""

from __future__ import annotations

from typing import Any

import pygame

from g5_pfd import (
    AMBER,
    BLACK,
    CYAN,
    DARK_PANEL,
    GREEN,
    H,
    LIGHT_GRAY,
    MID_GRAY,
    RED,
    W,
    WHITE,
    Lettering,
    PrimaryFlightDisplay,
    heading,
    panel,
)
from xplane_udp import G5State


class G5Renderer:
    def __init__(self, vspeeds: dict[str, Any], show_knob_badge: bool = False) -> None:
        self.vspeeds = vspeeds
        self.show_knob_badge = show_knob_badge
        self.canvas = pygame.Surface((W, H))
        self.knob_modes = ["BARO", "HDG", "ALT", "OBS"]
        self.knob_idx = 0
        self.menu_items = ["PFD", "HSI", "BARO", "HDG", "ALT", "OBS", "BRG1", "BRG2"]
        self.menu_idx = 0
        self.menu_open = False
        self.brg1_mode = "NAV1"
        self.brg2_mode = "OFF"

        self._type = Lettering()
        self._pfd = PrimaryFlightDisplay(self.canvas, self._type, vspeeds)
        self._no_data = self._type.glyph("NO X-PLANE DATA", 32, RED)
        self._pfd_no_data = self._type.glyph("NO X-PLANE DATA", 30, RED, 308)
        self._tiles = []
        for item in self.menu_items:
            # Pre-render the shading, border, and title of each dock tile.
            tile = pygame.Surface((150, 54))
            for y in range(54):
                tone = 58 - y * 33 // 53
                tile.fill((tone, tone + 6, tone + 14), (0, y, tile.get_width(), 1))
            pygame.draw.rect(tile, MID_GRAY, tile.get_rect(), 2)
            title_y = 27 if item in ("PFD", "HSI") else 15
            self._type.put(tile, item, 20, WHITE, (tile.get_width() // 2, title_y))
            self._tiles.append(tile)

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
            self._pfd.draw(state)
        if not state.connected:
            self._draw_no_data_overlay(page)
        if self.menu_open:
            self._draw_menu_overlay(page, state)
        elif page != "hsi":
            self._pfd_badges(demo_banner)
        if fps is not None:
            rect = pygame.Rect(380 if page == "hsi" else 4, 4, 86 if page == "hsi" else 88, 22)
            pygame.draw.rect(self.canvas, BLACK, rect, border_radius=10)
            label = self._type.glyph(f"{fps:.1f} FPS", 16, GREEN, rect.width - 8)
            self.canvas.blit(label, label.get_rect(center=rect.center))
        return self.canvas

    def _draw_hsi(self, state: G5State, demo_banner: bool = False) -> None:
        from g5_hsi import draw_hsi

        draw_hsi(self, state, demo_banner=demo_banner)

    def _pfd_badges(self, demo: bool):
        for text, color, size, rect in (
            (
                f"KNOB: {self.active_knob_mode()}" if self.show_knob_badge else None,
                CYAN,
                13,
                pygame.Rect(134, 453, 80, 20),
            ),
            ("DEMO" if demo else None, AMBER, 16, pygame.Rect(404, 453, 62, 20)),
        ):
            if text:
                panel(self.canvas, rect, color, 2, 12, DARK_PANEL)
                label = self._type.glyph(text, size, color, rect.width - 8)
                self.canvas.blit(label, label.get_rect(center=rect.center))

    def _draw_no_data_overlay(self, page: str) -> None:
        rect = pygame.Rect(130, 80, 338, 366) if page == "pfd" else pygame.Rect(164, 100, 312, 312)
        pygame.draw.line(self.canvas, RED, rect.topleft, rect.bottomright, 6)
        pygame.draw.line(self.canvas, RED, rect.topright, rect.bottomleft, 6)
        label = self._pfd_no_data if page == "pfd" else self._no_data
        center = (300, rect.centery) if page == "pfd" else rect.center
        banner = label.get_rect(center=center)
        panel(self.canvas, banner.inflate(20, 12), RED, 3)
        self.canvas.blit(label, banner)

    def _draw_menu_overlay(self, page: str, state: G5State) -> None:
        surf = self.canvas
        surf.fill(DARK_PANEL, (0, 324, W, H - 324))
        panel(surf, (2, 324, 636, 152), MID_GRAY, 3, 10, DARK_PANEL)
        values = {
            "HDG": heading(state.heading_bug_deg) if state.connected else "---°",
            "OBS": heading(state.obs_deg) if state.connected else "---°",
            "ALT": f"{state.altitude_bug_ft:.0f}" if state.connected else "----",
            "BARO": f"{state.baro_inhg:.2f}" if state.connected else "--.--",
            "BRG1": self.brg1_mode,
            "BRG2": self.brg2_mode,
        }
        for i, (item, tile) in enumerate(zip(self.menu_items, self._tiles)):
            row, col = divmod(i, 4)
            rect = surf.blit(tile, (11 + col * 156, 332 + row * 60))
            if item == page.upper():
                pygame.draw.rect(surf, GREEN, rect, 3)
                surf.fill(GREEN, (rect.centerx - 17, rect.bottom - 9, 34, 3))
            if i == self.menu_idx:
                pygame.draw.rect(surf, CYAN, rect, 4)
            if item in values:
                self._type.put(surf, values[item], 20, CYAN, (rect.centerx, rect.y + 38))
        self._type.put(surf, "TURN TO SELECT   ·   PRESS TO SET", 16, LIGHT_GRAY, (320, 460))
