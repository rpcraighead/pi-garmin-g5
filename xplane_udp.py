"""Native X-Plane 12 UDP RREF subscriber and CMND/DREF sender (zero plugins required)."""

from __future__ import annotations

import math
import socket
import struct
import threading
import time
from dataclasses import dataclass, field


# Verified against X-Plane 12/Resources/plugins/DataRefs.txt
DATAREFS: list[tuple[int, str]] = [
    (1, "sim/cockpit2/gauges/indicators/pitch_AHARS_deg_pilot"),
    (2, "sim/cockpit2/gauges/indicators/roll_AHARS_deg_pilot"),
    (3, "sim/cockpit2/gauges/indicators/heading_AHARS_deg_mag_pilot"),
    (4, "sim/cockpit2/gauges/indicators/slip_deg"),
    (5, "sim/cockpit2/gauges/indicators/turn_rate_heading_deg_pilot"),
    (6, "sim/cockpit2/gauges/indicators/airspeed_kts_pilot"),
    (7, "sim/cockpit2/gauges/indicators/altitude_ft_pilot"),
    (8, "sim/cockpit2/gauges/indicators/vvi_fpm_pilot"),
    (9, "sim/cockpit2/gauges/actuators/barometer_setting_in_hg_pilot"),
    (10, "sim/flightmodel/position/groundspeed"),
    (11, "sim/cockpit2/autopilot/heading_dial_deg_mag_pilot"),
    (12, "sim/cockpit2/autopilot/altitude_dial_ft"),
    (13, "sim/cockpit2/radios/indicators/hsi_hdef_dots_pilot"),
    (14, "sim/cockpit2/radios/indicators/hsi_vdef_dots_pilot"),
    (15, "sim/cockpit2/radios/indicators/hsi_display_horizontal_pilot"),
    (16, "sim/cockpit2/radios/indicators/hsi_display_vertical_pilot"),
    (17, "sim/cockpit2/radios/actuators/hsi_obs_deg_mag_pilot"),
    (18, "sim/cockpit2/radios/indicators/hsi_flag_from_to_pilot"),
    (20, "sim/cockpit2/gauges/indicators/ground_track_mag_pilot"),
    (21, "sim/flightmodel/position/magnetic_variation"),
    (22, "sim/cockpit2/gauges/indicators/airspeed_acceleration_kts_sec_pilot"),
    (23, "sim/cockpit2/gauges/indicators/true_airspeed_kts_pilot"),
    (24, "sim/cockpit2/temperature/outside_air_temp_degc"),
    (25, "sim/cockpit2/radios/actuators/HSI_source_select_pilot"),
    (26, "sim/cockpit2/radios/indicators/hsi_dme_distance_nm_pilot"),
    (27, "sim/cockpit2/radios/indicators/gps_dme_distance_nm"),
    (28, "sim/cockpit2/radios/indicators/nav1_relative_bearing_deg"),
    (29, "sim/cockpit2/radios/indicators/nav2_relative_bearing_deg"),
    (30, "sim/cockpit2/radios/indicators/gps_relative_bearing_deg"),
    (31, "sim/weather/aircraft/wind_now_direction_degt"),
    (32, "sim/weather/aircraft/wind_now_speed_msc"),
    (33, "sim/cockpit2/autopilot/flight_director_mode"),
    (34, "sim/cockpit2/autopilot/flight_director_pitch_deg"),
    (35, "sim/cockpit2/autopilot/flight_director_roll_deg"),
    (36, "sim/cockpit2/autopilot/heading_status"),
    (37, "sim/cockpit2/autopilot/nav_status"),
    (38, "sim/cockpit2/autopilot/altitude_hold_status"),
    (39, "sim/cockpit2/autopilot/vvi_status"),
    (40, "sim/cockpit2/autopilot/glideslope_status"),
    (41, "sim/cockpit2/electrical/bus_volts[0]"),
]

_IDX_TO_FIELD: dict[int, str] = {
    1: "pitch_deg",
    2: "roll_deg",
    3: "heading_deg",
    4: "slip_deg",
    5: "turn_rate_deg",
    6: "ias_kts",
    7: "altitude_ft",
    8: "vsi_fpm",
    9: "baro_inhg",
    10: "groundspeed_ms",
    11: "heading_bug_deg",
    12: "altitude_bug_ft",
    13: "hdef_dots",
    14: "vdef_dots",
    15: "hsi_h_active",
    16: "hsi_v_active",
    17: "obs_deg",
    18: "to_from",
    19: "page_dref_val",
    20: "ground_track_mag",
    21: "mag_var_deg",
    22: "ias_accel_kts_s",
    23: "tas_kts",
    24: "oat_c",
    25: "hsi_source",
    26: "hsi_dist_nm",
    27: "gps_dist_nm",
    28: "nav1_rel_brg_deg",
    29: "nav2_rel_brg_deg",
    30: "gps_rel_brg_deg",
    31: "wind_dir_true_deg",
    32: "wind_speed_ms",
    33: "fd_mode",
    34: "fd_pitch_deg",
    35: "fd_roll_deg",
    36: "ap_hdg_status",
    37: "ap_nav_status",
    38: "ap_alt_status",
    39: "ap_vs_status",
    40: "ap_gs_status",
    41: "bus_volts",
}


@dataclass
class G5State:
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    heading_deg: float = 0.0
    slip_deg: float = 0.0
    turn_rate_deg: float = 0.0
    ias_kts: float = 0.0
    altitude_ft: float = 0.0
    vsi_fpm: float = 0.0
    baro_inhg: float = 29.92
    groundspeed_ms: float = 0.0
    heading_bug_deg: float = 0.0
    altitude_bug_ft: float = 4500.0
    hdef_dots: float = 0.0
    vdef_dots: float = 0.0
    hsi_h_active: float = 0.0
    hsi_v_active: float = 0.0
    obs_deg: float = 360.0
    to_from: float = 0.0
    page_dref_val: float | None = None
    ground_track_mag: float = 0.0
    mag_var_deg: float = 0.0
    ias_accel_kts_s: float = 0.0
    tas_kts: float = 0.0
    oat_c: float = 15.0
    hsi_source: float = 2.0
    hsi_dist_nm: float = 0.0
    gps_dist_nm: float = 0.0
    nav1_rel_brg_deg: float = 0.0
    nav2_rel_brg_deg: float = 0.0
    gps_rel_brg_deg: float = 0.0
    wind_dir_true_deg: float = 0.0
    wind_speed_ms: float = 0.0
    fd_mode: float = 0.0
    fd_pitch_deg: float = 0.0
    fd_roll_deg: float = 0.0
    ap_hdg_status: float = 0.0
    ap_nav_status: float = 0.0
    ap_alt_status: float = 0.0
    ap_vs_status: float = 0.0
    ap_gs_status: float = 0.0
    bus_volts: float = 14.0
    connected: bool = False
    last_rx_time: float = field(default=0.0)

    @property
    def groundspeed_kts(self) -> float:
        return self.groundspeed_ms * 1.94384449

    @property
    def ground_track_mag_deg(self) -> float:
        return self.ground_track_mag % 360.0

    @property
    def wind_dir_mag_deg(self) -> float:
        return (self.wind_dir_true_deg - self.mag_var_deg) % 360.0

    @property
    def wind_speed_kts(self) -> float:
        return self.wind_speed_ms * 1.94384449

    @property
    def is_gps_source(self) -> bool:
        return int(round(self.hsi_source)) >= 2

    @property
    def nav_source_label(self) -> str:
        idx = max(0, min(3, int(round(self.hsi_source))))
        return ("VLOC1", "VLOC2", "GPS", "GPS2")[idx]

    @property
    def active_dist_nm(self) -> float:
        return self.gps_dist_nm if self.is_gps_source else self.hsi_dist_nm


def pack_rref_packet(freq: int, idx: int, dataref: str) -> bytes:
    """Pack an X-Plane UDP RREF subscription packet (413 bytes)."""
    dref_bytes = dataref.encode("ascii")[:399]
    return struct.pack("<5sii400s", b"RREF\x00", int(freq), int(idx), dref_bytes)


def pack_cmnd_packet(command: str) -> bytes:
    """Pack an X-Plane UDP CMND packet."""
    return b"CMND\x00" + command.encode("ascii") + b"\x00"


def pack_dref_packet(dataref: str, value: float) -> bytes:
    """Pack an X-Plane UDP DREF packet (509 bytes)."""
    dref_bytes = dataref.encode("ascii")[:499]
    return struct.pack("<5sf500s", b"DREF\x00", float(value), dref_bytes)


def parse_rref_response(packet: bytes) -> list[tuple[int, float]]:
    """Decode an X-Plane UDP RREF response packet into (idx, value) pairs."""
    if len(packet) < 5 or packet[:4] != b"RREF":
        return []
    out: list[tuple[int, float]] = []
    offset = 5
    while offset + 8 <= len(packet):
        idx, val = struct.unpack_from("<if", packet, offset)
        if not math.isnan(val) and not math.isinf(val):
            out.append((idx, val))
        offset += 8
    return out


class XPlaneUDPClient:
    """Background UDP client subscribing to X-Plane 12 AHRS & ADC datarefs."""

    def __init__(
        self,
        host: str,
        port: int = 49000,
        rate_hz: int = 30,
        rx_timeout_s: float = 2.5,
        page_dref: str | None = None,
        local_only: bool = False,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.rate_hz = int(rate_hz)
        self.rx_timeout_s = float(rx_timeout_s)
        self.page_dref = page_dref
        self.local_only = local_only
        self._core_rx: dict[int, float] = {}
        self._lock = threading.Lock()
        self._state = G5State()
        self._sock: socket.socket | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def active_datarefs(self) -> list[tuple[int, str]]:
        refs = list(DATAREFS)
        if self.page_dref:
            refs.append((19, self.page_dref))
        return refs

    def start(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.settimeout(0.25)
        self._sock.bind(("127.0.0.1" if self.local_only else "0.0.0.0", 0))
        self._subscribe(self.rate_hz)
        self._thread = threading.Thread(target=self._rx_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._subscribe(0)
            except OSError:
                pass
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _subscribe(self, freq: int) -> None:
        if self._sock is None:
            return
        addr = (self.host, self.port)
        for idx, dref in self.active_datarefs():
            self._sock.sendto(pack_rref_packet(freq, idx, dref), addr)

    def send_cmnd(self, command: str) -> None:
        if self._sock is None:
            return
        try:
            self._sock.sendto(pack_cmnd_packet(command), (self.host, self.port))
        except OSError:
            pass

    def send_dref(self, dataref: str, value: float) -> None:
        if self._sock is None:
            return
        try:
            self._sock.sendto(pack_dref_packet(dataref, value), (self.host, self.port))
        except OSError:
            pass

    def _rx_loop(self) -> None:
        last_resub = time.monotonic()
        while not self._stop.is_set() and self._sock is not None:
            now = time.monotonic()
            try:
                data, peer = self._sock.recvfrom(4096)
                pairs = parse_rref_response(data)
                if self.local_only:
                    pairs = [(idx, val) for idx, val in pairs if idx in _IDX_TO_FIELD] if peer[0] == "127.0.0.1" else []
                if pairs:
                    with self._lock:
                        for idx, val in pairs:
                            attr = _IDX_TO_FIELD.get(idx)
                            if attr:
                                setattr(self._state, attr, val)
                            if self.local_only and idx in (1, 2, 3, 6, 7):
                                self._core_rx[idx] = now
                        self._state.last_rx_time = now
                        self._state.connected = self._core_is_fresh(now)
            except TimeoutError:
                pass
            except OSError as exc:
                # Windows reports ICMP Port Unreachable as WSAECONNRESET when
                # X-Plane has not started yet. Keep retrying on the same socket.
                if not self.local_only or getattr(exc, "winerror", None) != 10054:
                    break

            with self._lock:
                age = now - self._state.last_rx_time if self._state.last_rx_time else 999.0
                if age > self.rx_timeout_s or not self._core_is_fresh(now):
                    self._state.connected = False

            if not self._state.connected and (now - last_resub) >= 5.0:
                try:
                    self._subscribe(self.rate_hz)
                except OSError:
                    pass
                last_resub = now

    def _core_is_fresh(self, now: float) -> bool:
        return not self.local_only or (
            len(self._core_rx) == 5 and now - min(self._core_rx.values()) <= self.rx_timeout_s
        )

    def snapshot(self) -> G5State:
        with self._lock:
            now = time.monotonic()
            s = G5State(**self._state.__dict__)
            if s.last_rx_time == 0.0 or (now - s.last_rx_time) > self.rx_timeout_s or not self._core_is_fresh(now):
                s.connected = False
            return s


class DemoFlightSource:
    """Offline synthetic AHRS/ADC source for testing and visual QA."""

    def __init__(self, preset: str | None = None) -> None:
        self.preset = preset
        self._t0 = time.monotonic()
        self._baro = 29.92
        self._hdg_bug = 270.0
        self._alt_bug = 4500.0
        self._obs = 275.0

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def send_cmnd(self, command: str) -> None:
        if command == "sim/instruments/barometer_up":
            self._baro = min(31.0, round(self._baro + 0.01, 2))
        elif command == "sim/instruments/barometer_down":
            self._baro = max(28.0, round(self._baro - 0.01, 2))
        elif command == "sim/autopilot/heading_up":
            self._hdg_bug = (self._hdg_bug + 1.0) % 360.0
        elif command == "sim/autopilot/heading_down":
            self._hdg_bug = (self._hdg_bug - 1.0) % 360.0
        elif command == "sim/autopilot/altitude_up":
            self._alt_bug += 100.0
        elif command == "sim/autopilot/altitude_down":
            self._alt_bug = max(0.0, self._alt_bug - 100.0)
        elif command == "sim/radios/obs_HSI_up":
            self._obs = (self._obs + 1.0) % 360.0
        elif command == "sim/radios/obs_HSI_down":
            self._obs = (self._obs - 1.0) % 360.0

    @staticmethod
    def _smoothstep(u: float) -> float:
        x = 0.0 if u <= 0.0 else (1.0 if u >= 1.0 else u)
        return x * x * (3.0 - 2.0 * x)

    @classmethod
    def _pulse(cls, t: float, t0: float, t1: float, t2: float, t3: float) -> float:
        if t <= t0 or t >= t3:
            return 0.0
        if t < t1:
            return cls._smoothstep((t - t0) / (t1 - t0))
        if t <= t2:
            return 1.0
        return 1.0 - cls._smoothstep((t - t2) / (t3 - t2))

    @classmethod
    def _pulse_integral(cls, t: float, t0: float, t1: float, t2: float, t3: float) -> float:
        if t <= t0:
            return 0.0
        total = 0.0
        d_up = t1 - t0
        if t <= t1:
            u = (t - t0) / d_up
            return d_up * (u * u * u - 0.5 * u * u * u * u)
        total += 0.5 * d_up
        if t <= t2:
            return total + (t - t1)
        total += t2 - t1
        d_dn = t3 - t2
        if t < t3:
            u = (t - t2) / d_dn
            return total + d_dn * (u - (u * u * u - 0.5 * u * u * u * u))
        return total + 0.5 * d_dn

    def snapshot(self, now_s: float | None = None) -> G5State:
        now = time.monotonic() if now_s is None else now_s
        if self.preset == "nodata":
            return G5State(connected=False)
        if self.preset == "cruise":
            return G5State(
                pitch_deg=1.5,
                roll_deg=0.0,
                heading_deg=270.0,
                slip_deg=0.0,
                turn_rate_deg=0.0,
                ias_kts=105.0,
                altitude_ft=4500.0,
                vsi_fpm=0.0,
                baro_inhg=self._baro,
                groundspeed_ms=112.0 / 1.94384449,
                heading_bug_deg=self._hdg_bug,
                altitude_bug_ft=self._alt_bug,
                hdef_dots=-0.45,
                vdef_dots=0.35,
                hsi_h_active=1.0,
                hsi_v_active=1.0,
                obs_deg=self._obs,
                to_from=1.0,
                ground_track_mag=276.0,
                ias_accel_kts_s=0.4,
                tas_kts=114.0,
                oat_c=12.0,
                hsi_source=2.0,
                gps_dist_nm=14.2,
                nav1_rel_brg_deg=35.0,
                gps_rel_brg_deg=5.0,
                wind_dir_true_deg=295.0,
                wind_speed_ms=12.0 / 1.94384449,
                fd_mode=2.0,
                fd_pitch_deg=1.5,
                fd_roll_deg=0.0,
                ap_hdg_status=2.0,
                ap_alt_status=2.0,
                bus_volts=14.1,
                connected=True,
                last_rx_time=now,
            )
        if self.preset == "bank":
            return G5State(
                pitch_deg=8.0,
                roll_deg=18.0,
                heading_deg=312.0,
                slip_deg=-1.8,
                turn_rate_deg=3.6,
                ias_kts=74.0,
                altitude_ft=3240.0,
                vsi_fpm=650.0,
                baro_inhg=29.88,
                groundspeed_ms=78.0 / 1.94384449,
                heading_bug_deg=330.0,
                altitude_bug_ft=5000.0,
                hdef_dots=0.8,
                vdef_dots=-0.5,
                hsi_h_active=1.0,
                hsi_v_active=1.0,
                obs_deg=325.0,
                to_from=1.0,
                ground_track_mag=318.0,
                ias_accel_kts_s=1.2,
                tas_kts=81.0,
                oat_c=10.0,
                hsi_source=2.0,
                gps_dist_nm=18.6,
                nav1_rel_brg_deg=330.0,
                gps_rel_brg_deg=14.0,
                wind_dir_true_deg=265.0,
                wind_speed_ms=14.0 / 1.94384449,
                fd_mode=2.0,
                fd_pitch_deg=9.0,
                fd_roll_deg=21.0,
                ap_hdg_status=2.0,
                ap_alt_status=1.0,
                ap_vs_status=2.0,
                bus_volts=14.2,
                connected=True,
                last_rx_time=now,
            )
        if self.preset == "vloc":
            return G5State(
                pitch_deg=-2.5,
                roll_deg=-4.0,
                heading_deg=84.0,
                slip_deg=0.4,
                turn_rate_deg=-0.8,
                ias_kts=90.0,
                altitude_ft=2460.0,
                vsi_fpm=-450.0,
                baro_inhg=30.04,
                groundspeed_ms=85.0 / 1.94384449,
                heading_bug_deg=90.0,
                altitude_bug_ft=2000.0,
                hdef_dots=-0.6,
                vdef_dots=0.35,
                hsi_h_active=1.0,
                hsi_v_active=1.0,
                obs_deg=88.0,
                to_from=1.0,
                ground_track_mag=80.0,
                ias_accel_kts_s=-0.5,
                tas_kts=94.0,
                oat_c=14.0,
                hsi_source=0.0,
                hsi_dist_nm=6.4,
                nav1_rel_brg_deg=4.0,
                gps_rel_brg_deg=330.0,
                wind_dir_true_deg=135.0,
                wind_speed_ms=11.0 / 1.94384449,
                fd_mode=2.0,
                fd_pitch_deg=-3.0,
                fd_roll_deg=-6.0,
                ap_nav_status=2.0,
                ap_gs_status=2.0,
                bus_volts=14.0,
                connected=True,
                last_rx_time=now,
            )

        # 76-second smooth cyclic Cessna 172S routine:
        # 0..12s level flight -> 12..30s climbing right turn -> 30..44s level cruise
        # -> 44..64s descending left turn -> 64..76s roll-out & re-stabilize
        cycle_s = 76.0
        t = (now - self._t0) % cycle_s
        climb_p = self._pulse(t, 12.0, 15.0, 27.0, 30.0)       # effective width 15.0s
        desc_p = self._pulse(t, 44.0, 47.0, 60.5, 64.0)        # effective width 16.75s
        high_cruise_p = self._pulse(t, 28.0, 31.5, 43.0, 46.5)

        climb_vsi = 650.0
        alt_gain = 15.0 * (climb_vsi / 60.0)                   # +162.5 ft
        desc_vsi = -(alt_gain / 16.75) * 60.0                  # -582.1 fpm

        climb_int = self._pulse_integral(t, 12.0, 15.0, 27.0, 30.0)
        desc_int = self._pulse_integral(t, 44.0, 47.0, 60.5, 64.0)

        vsi = climb_vsi * climb_p + desc_vsi * desc_p
        alt = 4500.0 + climb_int * (climb_vsi / 60.0) + desc_int * (desc_vsi / 60.0)

        turn_right_rate = 3.6                                  # +54.0 deg right turn
        turn_left_rate = -(turn_right_rate * 15.0) / 16.75     # -3.22 deg/s left return
        turn_rate = turn_right_rate * climb_p + turn_left_rate * desc_p
        hdg = (270.0 + climb_int * turn_right_rate + desc_int * turn_left_rate) % 360.0

        roll = 18.0 * climb_p - 20.0 * desc_p
        pitch = 1.5 + 6.0 * climb_p - 5.0 * desc_p
        ias = 105.0 - 31.0 * climb_p + 3.0 * high_cruise_p - 13.0 * desc_p
        omega = 2.0 * math.pi / cycle_s
        slip = 1.4 * climb_p * math.sin(6.0 * omega * t) - 1.4 * desc_p * math.sin(6.0 * omega * t)
        hdef = 1.2 * math.sin(2.0 * omega * t)
        vdef = 0.9 * math.cos(2.0 * omega * t)

        is_climbs_or_desc = climb_p > 0.15 or desc_p > 0.15
        ias_accel = -1.6 if (12.0 <= t <= 16.0) else (1.4 if (28.0 <= t <= 33.0) else (-0.8 if (44.0 <= t <= 48.0) else (0.9 if (61.0 <= t <= 65.0) else 0.0)))
        tas = ias * (1.0 + alt / 1000.0 * 0.018)
        trk = (hdg + 5.5 * math.cos(omega * t)) % 360.0

        return G5State(
            pitch_deg=pitch,
            roll_deg=roll,
            heading_deg=hdg,
            slip_deg=slip,
            turn_rate_deg=turn_rate,
            ias_kts=ias,
            altitude_ft=alt,
            vsi_fpm=vsi,
            baro_inhg=self._baro,
            groundspeed_ms=(tas - 6.0) / 1.94384449,
            heading_bug_deg=self._hdg_bug,
            altitude_bug_ft=self._alt_bug,
            hdef_dots=hdef,
            vdef_dots=vdef,
            hsi_h_active=1.0,
            hsi_v_active=1.0,
            obs_deg=self._obs,
            to_from=1.0,
            ground_track_mag=trk,
            ias_accel_kts_s=ias_accel,
            tas_kts=tas,
            oat_c=14.0 - (alt - 4500.0) * 0.002,
            hsi_source=2.0,
            gps_dist_nm=max(1.2, 16.0 - 0.15 * t),
            nav1_rel_brg_deg=(35.0 - (hdg - 270.0)) % 360.0,
            gps_rel_brg_deg=(self._obs - hdg) % 360.0,
            wind_dir_true_deg=295.0,
            wind_speed_ms=12.0 / 1.94384449,
            fd_mode=2.0,
            fd_pitch_deg=pitch + (1.0 if climb_p > 0.2 else (-0.8 if desc_p > 0.2 else 0.0)),
            fd_roll_deg=roll * 1.1,
            ap_hdg_status=2.0,
            ap_alt_status=1.0 if is_climbs_or_desc else 2.0,
            ap_vs_status=2.0 if is_climbs_or_desc else 0.0,
            bus_volts=14.1,
            connected=True,
            last_rx_time=now,
        )
