"""Smoke-test a frozen desktop build against a local X-Plane UDP fixture."""
from pathlib import Path
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading

import pygame


def verify(command):
    with tempfile.TemporaryDirectory(prefix="g5-smoke-") as tmp, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sim:
        data_dir = Path(tmp)
        live = data_dir / "live.png"
        offline = data_dir / "offline.png"
        sim.bind(("127.0.0.1", 0))
        port = sim.getsockname()[1]
        sim.settimeout(.1)
        stop = threading.Event()
        captures = set()
        peers = set()
        state = [(1, 6), (2, 20), (3, 271), (6, 110), (7, 4380)]
        packet = b"RREF\0" + b"".join(struct.pack("<if", idx, val) for idx, val in state)

        def run_sim():
            while not stop.is_set():
                try:
                    data, peer = sim.recvfrom(1024)
                    if data.startswith(b"RREF\0"):
                        freq, idx = struct.unpack_from("<ii", data, 5)
                        if freq:
                            peers.add(peer)
                            captures.add(idx)
                            sim.sendto(packet, peer)
                        else:
                            peers.discard(peer)
                except TimeoutError:
                    for peer in peers:
                        sim.sendto(packet, peer)

        responder = threading.Thread(target=run_sim)
        responder.start()
        base = list(command) + ["--no-serial", "--frames", "18", "--settings", str(data_dir / "settings.json")]
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
        try:
            subprocess.run(base + ["--port", str(port), "--screenshot", str(live)], env=env, check=True, timeout=40)
        finally:
            stop.set()
            responder.join()
        assert {i for i, _ in state} <= captures, f"Missing RREF subscriptions: {captures}"
        # The bound port remains reserved for the offline test but sends no telemetry.
        subprocess.run(base + ["--port", str(port), "--screenshot", str(offline)], env=env, check=True, timeout=40)
        live_img, off_img = map(pygame.image.load, (str(live), str(offline)))
        assert live_img.get_size() == off_img.get_size() == (640, 480)
        assert live_img.get_at((130, 80)) != off_img.get_at((130, 80)), "Missing live/offline visual distinction."
        print(f"PASS: {len(captures)} RREF subscriptions; live and offline 640×480 frames verified.")


if __name__ == "__main__":
    bin_path = Path(sys.argv[1]).resolve()
    launcher = sys.argv[2:]
    verify([*launcher, str(bin_path)])
