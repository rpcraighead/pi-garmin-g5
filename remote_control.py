"""Lightweight HTTP + UDP remote page switcher for standalone Garmin G5 on Raspberry Pi 3."""

from __future__ import annotations

import json
import queue
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

_HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Garmin G5 Display Control</title>
<style>
  body{margin:0;background:#0b111a;color:#f1f5f9;font-family:system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:100vh;gap:16px}
  h1{margin:0 0 8px;font-size:20px;color:#38bdf8;letter-spacing:.04em}
  .status{font-size:16px;padding:8px 16px;border:1px solid #334155;border-radius:8px;background:#111827}
  .row{display:flex;gap:12px;flex-wrap:wrap;justify-content:center}
  button{font-size:20px;font-weight:700;padding:18px 30px;border-radius:12px;border:2px solid #38bdf8;background:#1e293b;color:#f8fafc;cursor:pointer;min-width:120px}
  button.primary{background:#0284c7;border-color:#7dd3fc}
  button:active{transform:scale(.97)}
</style>
</head>
<body>
  <h1>GARMIN G5 DISPLAY</h1>
  <div class="status">Active Page: <strong id="pg">...</strong></div>
  <div class="row">
    <button onclick="send('/pfd')">PFD</button>
    <button onclick="send('/hsi')">HSI</button>
    <button class="primary" onclick="send('/toggle')">TOGGLE</button>
  </div>
<script>
async function send(path){
  const r = await fetch(path);
  const d = await r.json();
  document.getElementById('pg').textContent = d.page.toUpperCase();
}
send('/status');
setInterval(()=>send('/status'), 2000);
</script>
</body>
</html>
"""


class RemoteControlServer:
    """Runs optional HTTP (:8085) and UDP (:49005) listeners to switch PFD <-> HSI."""

    def __init__(
        self,
        http_port: int = 8085,
        udp_port: int = 49005,
        get_page: Callable[[], str] | None = None,
    ) -> None:
        self.http_port = int(http_port)
        self.udp_port = int(udp_port)
        self._get_page = get_page or (lambda: "pfd")
        self.commands: queue.SimpleQueue[str] = queue.SimpleQueue()
        self._stop = threading.Event()
        self._httpd: ThreadingHTTPServer | None = None
        self._http_thread: threading.Thread | None = None
        self._udp_sock: socket.socket | None = None
        self._udp_thread: threading.Thread | None = None

    def start(self) -> None:
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                path = self.path.split("?", 1)[0].rstrip("/") or "/"
                if path == "/":
                    body = _HTML_PAGE.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                cur = parent._get_page()
                if path == "/pfd":
                    parent.commands.put("pfd")
                    cur = "pfd"
                elif path == "/hsi":
                    parent.commands.put("hsi")
                    cur = "hsi"
                elif path == "/toggle":
                    parent.commands.put("toggle")
                    cur = "hsi" if cur == "pfd" else "pfd"
                elif path != "/status":
                    self.send_error(404)
                    return

                payload = json.dumps({"page": cur}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        if self.http_port >= 0:
            self._httpd = ThreadingHTTPServer(("0.0.0.0", self.http_port), Handler)
            self.http_port = self._httpd.server_address[1]
            self._http_thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
            self._http_thread.start()

        if self.udp_port >= 0:
            self._udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._udp_sock.settimeout(0.25)
            self._udp_sock.bind(("0.0.0.0", self.udp_port))
            self.udp_port = self._udp_sock.getsockname()[1]
            self._udp_thread = threading.Thread(target=self._udp_loop, daemon=True)
            self._udp_thread.start()

    def _udp_loop(self) -> None:
        while not self._stop.is_set() and self._udp_sock is not None:
            try:
                data, _ = self._udp_sock.recvfrom(256)
            except TimeoutError:
                continue
            except OSError:
                break
            cmd = data.decode("ascii", errors="ignore").strip().lower()
            if cmd in {"pfd", "hsi", "toggle"}:
                self.commands.put(cmd)

    def poll_commands(self) -> list[str]:
        out: list[str] = []
        while not self.commands.empty():
            try:
                out.append(self.commands.get_nowait())
            except queue.Empty:
                break
        return out

    def stop(self) -> None:
        self._stop.set()
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except OSError:
                pass
            self._httpd = None
        if self._udp_sock is not None:
            try:
                self._udp_sock.close()
            except OSError:
                pass
            self._udp_sock = None
        if self._http_thread is not None:
            self._http_thread.join(timeout=1.0)
        if self._udp_thread is not None:
            self._udp_thread.join(timeout=1.0)
