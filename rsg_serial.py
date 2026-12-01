"""Optional RealSimGear G5 USB serial reader (115200 baud)."""

from __future__ import annotations

import glob
import queue
import threading
from typing import Any, Callable


def parse_rsg_token(line: str, cfg: dict[str, Any]) -> str | None:
    """Map a raw RealSimGear serial token to CW, CCW, PRESS, or POWER."""
    tok = line.strip().upper()
    if not tok:
        return None
    # Ignore explicit button-release notifications such as "BTN_G5_KNOB=0" or "BTN_ENC:0"
    if tok.endswith("=0") or tok.endswith(":0"):
        return None
    # Handle tokens with suffix such as "ENC_CW=1" or "BTN_ENC:1"
    base = tok.split("=")[0].split(":")[0].strip()

    for key, evt in (
        ("cw_tokens", "CW"),
        ("ccw_tokens", "CCW"),
        ("press_tokens", "PRESS"),
        ("power_tokens", "POWER"),
    ):
        for pat in cfg.get(key, []):
            p = pat.upper()
            if base == p or tok == p or tok.startswith(p + " "):
                return evt

    if cfg.get("strict_tokens", False):
        return None
    if "CW" in base and "CCW" not in base:
        return "CW"
    if "CCW" in base:
        return "CCW"
    if ("ENC" in base or "KNOB" in base) and (base.endswith("_UP") or base.endswith("UP")):
        return "CW"
    if ("ENC" in base or "KNOB" in base) and (
        base.endswith("_DN") or base.endswith("DN") or base.endswith("DOWN")
    ):
        return "CCW"
    if "PWR" in base or "POWER" in base:
        return "POWER"
    if "BTN" in base or "PRESS" in base:
        return "PRESS"
    return None


def find_serial_port(configured: str) -> str | None:
    if configured and configured != "auto":
        return configured
    candidates = sorted(glob.glob("/dev/serial/by-id/*")) + sorted(
        glob.glob("/dev/ttyACM*") + glob.glob("/dev/ttyUSB*")
    )
    return candidates[0] if candidates else None


class SerialLineFramer:
    """Handle split USB reads, CR/LF, and drop overlong lines in their entirety."""

    def __init__(self):
        self.buffer = bytearray()
        self.discarding = False

    def feed(self, chunk):
        for byte in chunk:
            if byte in (10, 13):
                if self.buffer and not self.discarding:
                    yield bytes(self.buffer)
                self.buffer.clear()
                self.discarding = False
            elif not self.discarding:
                if len(self.buffer) == 128:
                    self.buffer.clear()
                    self.discarding = True
                else:
                    self.buffer.append(byte)


class RealSimGearSerial:
    """Non-blocking background reader for the RealSimGear G5 knob/button USB interface."""

    def __init__(
        self, cfg: dict[str, Any], port_override: str | None = None,
        *, discover: Callable[[str], str | None] = find_serial_port, strict_tokens: bool = False,
    ) -> None:
        self.cfg = dict(cfg, strict_tokens=True) if strict_tokens else cfg
        self.port_override = port_override
        self.discover = discover
        self.strict_tokens = strict_tokens
        self.last_error: str | None = None
        self.events: queue.SimpleQueue[str] = queue.SimpleQueue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.active_port: str | None = None

    def start(self) -> None:
        if not self.cfg.get("enabled", True) and not self.port_override:
            return
        try:
            import serial  # noqa: F401
        except ImportError:
            self.last_error = "pyserial is not installed"
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def poll_events(self) -> list[str]:
        out: list[str] = []
        while not self.events.empty():
            try:
                out.append(self.events.get_nowait())
            except queue.Empty:
                break
        return out

    def _run(self) -> None:
        import serial

        baud = int(self.cfg.get("baudrate", 115200))
        while not self._stop.is_set():
            port = self.discover(self.port_override or str(self.cfg.get("port", "auto")))
            if not port:
                self._stop.wait(2.0)
                continue
            try:
                with serial.Serial(port, baudrate=baud, timeout=0.2, dsrdtr=False, rtscts=False) as ser:
                    try:
                        ser.dtr = True
                        ser.rts = True
                    except Exception:
                        pass
                    self.active_port = port
                    self.last_error = None
                    print(f"[RSG] Connected to {port} @ {baud} baud", flush=True)
                    framer = SerialLineFramer() if self.strict_tokens else None
                    while not self._stop.is_set():
                        if framer is None:
                            lines = (ser.readline(),)
                        else:
                            chunk = ser.read(min(ser.in_waiting, 256) or 1)
                            lines = framer.feed(chunk)
                        for raw in lines:
                            line = raw.decode("ascii", errors="replace").strip()
                            if not line or line.startswith(("\\", "#")):
                                continue
                            evt = parse_rsg_token(line, self.cfg)
                            if not self.strict_tokens:
                                print(f"[RSG] RX {line!r} -> {evt}", flush=True)
                            if evt:
                                self.events.put(evt)
            except Exception as exc:
                print(f"[RSG] Serial error on {port}: {exc}", flush=True)
                self.last_error = str(exc)
                self.active_port = None
                self._stop.wait(2.0)
        self.active_port = None


def probe_serial(port: str | None = None, baudrate: int = 115200) -> int:
    import serial

    target = find_serial_port(port or "auto")
    if not target:
        print("No USB serial device found (/dev/ttyACM* or /dev/ttyUSB*).")
        return 1
    print(f"Listening on {target} @ {baudrate} baud. Turn the G5 knob or press buttons (Ctrl+C to stop)...")
    with serial.Serial(target, baudrate=baudrate, timeout=0.2) as ser:
        while True:
            raw = ser.readline()
            if raw:
                print(f"RX: {raw!r}")
