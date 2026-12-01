"""Desktop setup, safe port selection and actual loopback RREF integration."""
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pygame
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pc_app import choose_display, read_settings, select_port, write_settings
from rsg_serial import RealSimGearSerial, SerialLineFramer, parse_rsg_token
from xplane_udp import XPlaneUDPClient


def test_display_defaults_and_saved_selection():
    desk = (1920, 1080)
    g5 = (640, 480)
    assert choose_display([desk], {}, None) == (0, False)
    assert choose_display([desk, g5], {}, None) == (1, True)
    assert choose_display([desk, g5, g5], {}, None) == (0, False)
    assert choose_display([desk, g5], {}, 0) == (0, True)
    assert choose_display([desk, g5], {}, None, force_window=True) == (1, False)
    assert choose_display([desk, g5, g5], {"display": 2, "size": [640, 480], "fullscreen": True}, None) == (2, True)
    assert choose_display([desk], {"display": 1, "size": [640, 480]}, None) == (0, False)
    with pytest.raises(ValueError):
        choose_display([desk], {}, 1)


def test_preserve_preferences_and_handle_invalid_json(tmp_path):
    p = tmp_path / "g5" / "prefs.json"
    assert read_settings(p) == {}
    wanted = {"display": 2, "fullscreen": True, "size": [640, 480], "page": "hsi"}
    assert write_settings(p, wanted)
    assert read_settings(p) == wanted
    assert list(p.parent.iterdir()) == [p]
    p.write_text("[1]")
    assert read_settings(p) == {}


def port(device, description, vid=None, pid=None, serial_number=None):
    return SimpleNamespace(device=device, description=description, vid=vid, pid=pid,
                           serial_number=serial_number)


def test_serial_selects_only_unambiguous_g5_and_tracks_renumbering():
    other = port("COM1", "Generic USB Serial", 1, 2, "id")
    other_rsg = port("COM2", "RealSimGear G1000")
    g5 = port("COM4", "RealSimGear G5v2", 3, 4, "g5")
    assert select_port([other, other_rsg]) is None
    assert select_port([g5, other, other_rsg]) == "COM4"
    assert select_port([g5, port("COM5", "RealSimGear G5")]) is None
    assert select_port([g5], mode="off") is None
    assert select_port([other], {"usb": [1, 2, "id"]}, "selected") == "COM1"
    other.device = "COM3"
    assert select_port([other], {"usb": [1, 2, "id"]}, "selected") == "COM3"
    assert select_port([other], {"usb": [1, 2, None]}, "selected") is None
    assert select_port([other, port("COM6", "", 1, 2, "id")], {"usb": [1, 2, "id"]}, "selected") is None


def test_serial_framing_preserves_splits_and_discards_overrun():
    f = SerialLineFramer()
    assert list(f.feed(b"ENC_")) == []
    assert list(f.feed(b"CW\r\nBTN_PWR\n")) == [b"ENC_CW", b"BTN_PWR"]
    assert list(f.feed(b"?" * 129 + b"ENC_CW\nENC_CCW\r")) == [b"ENC_CCW"]
    cfg = {"cw_tokens": ["ENC_CW"], "press_tokens": ["BTN_KNOB"], "strict_tokens": True}
    assert parse_rsg_token("ENC_CW=1", cfg) == "CW"
    assert parse_rsg_token("BTN_KNOB=0", cfg) is None
    assert parse_rsg_token("UNRELATED_BTN_PRESS", cfg) is None


def test_desktop_serial_reads_actual_os_pseudoterminal():
    if not hasattr(os, "openpty"):
        pytest.skip("POSIX pseudoterminal only")
    pytest.importorskip("serial")
    fd, tty = os.openpty()
    worker = RealSimGearSerial(
        {"cw_tokens": ["ENC_CW"], "power_tokens": ["BTN_PWR"]},
        port_override=os.ttyname(tty), strict_tokens=True,
    )
    worker.start()
    try:
        end = time.monotonic() + 2
        while worker.active_port is None and time.monotonic() < end:
            time.sleep(0.02)
        assert worker.active_port is not None, worker.last_error
        os.write(fd, b"ENC_")
        time.sleep(0.25)
        assert worker.poll_events() == []
        os.write(fd, b"CW\r\nUNRELATED_BTN_PRESS\nBTN_PWR\n")
        end = time.monotonic() + 2
        events = []
        while len(events) < 2 and time.monotonic() < end:
            events.extend(worker.poll_events())
            time.sleep(0.02)
        assert events == ["CW", "POWER"]
    finally:
        worker.stop()
        os.close(fd)
        os.close(tty)


def send_state(sock, peer, items):
    sock.sendto(b"RREF\0" + b"".join(struct.pack("<if", i, value) for i, value in items), peer)


CORE = [(1, 6), (2, 12), (3, 271), (6, 110), (7, 4380)]


def test_local_client_rejects_partial_then_reconnects_and_unsubscribes():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sim:
        sim.bind(("127.0.0.1", 0))
        sim.settimeout(2)
        client = XPlaneUDPClient("127.0.0.1", sim.getsockname()[1], rx_timeout_s=.35, local_only=True)
        client.start()
        try:
            data, peer = sim.recvfrom(1024)
            assert data.startswith(b"RREF\0")
            assert peer[0] == "127.0.0.1"
            send_state(sim, peer, [(1, 6), (999, 12), (7, float("nan"))])
            time.sleep(.06)
            assert not client.snapshot().connected
            send_state(sim, peer, CORE)
            deadline = time.monotonic() + 1
            while not client.snapshot().connected and time.monotonic() < deadline:
                time.sleep(.01)
            assert client.snapshot().connected
            assert client.snapshot().altitude_ft == 4380
            time.sleep(.38)
            assert not client.snapshot().connected
            send_state(sim, peer, CORE)
            time.sleep(.06)
            assert client.snapshot().connected
        finally:
            client.stop()
        freqs = set()
        while 0 not in freqs:
            data, _ = sim.recvfrom(1024)
            freqs.add(struct.unpack_from("<i", data, 5)[0])
        assert freqs == {0, 30}


def test_app_entry_point_uses_fresh_sim_data_not_demo(tmp_path):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sim:
        sim.bind(("127.0.0.1", 0))
        sim.settimeout(.1)
        stop = threading.Event()
        subscriptions = set()
        peers = set()

        def serve():
            while not stop.is_set():
                try:
                    data, peer = sim.recvfrom(1024)
                    if data.startswith(b"RREF\0"):
                        freq, idx = struct.unpack_from("<ii", data, 5)
                        if freq:
                            peers.add(peer)
                            subscriptions.add(idx)
                            send_state(sim, peer, CORE)
                except TimeoutError:
                    for peer in peers:
                        send_state(sim, peer, CORE)

        server = threading.Thread(target=serve)
        server.start()
        png = tmp_path / "live.png"
        offline = tmp_path / "offline.png"
        exe = [sys.executable, str(ROOT / "pc_app.py")]
        base = ["--no-serial", "--frames", "16", "--settings", str(tmp_path / "prefs.json")]
        try:
            subprocess.run(exe + ["--port", str(sim.getsockname()[1]), "--screenshot", str(png)] + base,
                           env=dict(os.environ, SDL_VIDEODRIVER="dummy"), check=True, timeout=8)
        finally:
            stop.set()
            server.join()
        assert {1, 2, 3, 6, 7} <= subscriptions
        sim.close()
        subprocess.run(exe + ["--port", "64999", "--screenshot", str(offline)] + base,
                       env=dict(os.environ, SDL_VIDEODRIVER="dummy"), check=True, timeout=8)
        live_image, offline_image = pygame.image.load(png), pygame.image.load(offline)
        assert live_image.get_size() == offline_image.get_size() == (640, 480)
        assert [*live_image.get_at((130, 80))][:3] != [*offline_image.get_at((130, 80))][:3]
