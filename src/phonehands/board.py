"""phonehands.board -- drive the BLE HID dongle over its USB CDC port.

Design notes
------------
* Port discovery is by *handshake*, never by COM number: any candidate port is
  asked ``{"op":"ping"}`` and only the one answering ``who=phonehands`` is used.
  Other boards (e.g. ZMK keyboards on USB 1D50:615E) cannot be matched by this.
* Only ports with the dongle's USB vendor id (0x2886, Seeed / CircuitPython) are probed.
* Arming is scoped to the operation: every mutating entry point arms with a short
  TTL, does its work, and disarms. The board itself also disarms on silence.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

import serial
from serial.tools import list_ports

VID = 0x2886          # Seeed / CircuitPython on this board
WHO = "phonehands"
HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
USER_CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "phonehands")
USER_CALIB = os.path.join(USER_CONFIG_DIR, "calib.json")
LEGACY_CALIB = os.path.join(REPO_ROOT, "bridge", "calib.json")

# One canonical calibration file, used by the CLI *and* the MCP server, whether
# the package is installed or run from a checkout. A calibration learned in one
# of them must never be invisible to the other.
CALIB_PATH = os.environ.get("PHONEHANDS_CALIB") or USER_CALIB

DEFAULT_CALIB = {
    # HID units per screen point, measured by phone_calibrate.
    "gain_x": 1.0,
    "gain_y": 1.0,
    "x_scale": None,
    "y_scale": None,
    "x_off": 0.0,
    "y_off": 0.0,
    "screen_w": 414,
    "screen_h": 896,
    "step": 12,
    "delay": 0.008,
    "home_px": [0, 0],
    "pointer_mode": "relative",  # "relative" | "absolute"
}


class BoardError(RuntimeError):
    pass


def _seed_calib(target: str) -> bool:
    """Copy a legacy in-repo calibration to the canonical location, once.

    Older checkouts kept `bridge/calib.json` inside the repository. If that file
    exists and the canonical one does not, adopt it — otherwise a live session
    would silently lose its measured gains after upgrading.
    """
    if os.path.exists(target):
        return False
    if not os.path.exists(LEGACY_CALIB):
        return False
    if os.path.abspath(target) == os.path.abspath(LEGACY_CALIB):
        return False
    try:
        with open(LEGACY_CALIB, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return False
    try:
        os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
        return True
    except Exception:
        return False


def load_calib(path: str | None = None) -> dict:
    target = path or CALIB_PATH
    _seed_calib(target)
    try:
        with open(target, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        out = dict(DEFAULT_CALIB)
        out.update({k: v for k, v in data.items() if k in DEFAULT_CALIB})
        return out
    except Exception:
        return dict(DEFAULT_CALIB)


def save_calib(calib: dict, path: str | None = None) -> None:
    target = path or CALIB_PATH
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(calib, fh, indent=2)
        fh.write("\n")


def candidate_ports() -> list[str]:
    found = []
    for p in list_ports.comports():
        if p.vid == VID:
            found.append(p.device)
    return found


def _norm_coord(val: float, span: float) -> int:
    """Convert point coordinate (0..span) to 0..10000 HID absolute units."""
    if span <= 0:
        return 5000
    return max(0, min(10000, int(round((val / span) * 10000))))


class Board:
    def __init__(self, port: str | None = None, baud: int = 115200):
        self.port = port or self._discover()
        self.ser = serial.Serial(self.port, baud, timeout=0.05, write_timeout=1)
        time.sleep(0.15)
        self.ser.reset_input_buffer()
        info = self.command("ping")
        if info.get("who") != WHO:
            raise BoardError(f"{self.port} is not a phonehands board: {info}")
        self.info = info
        self._armed_until = 0.0

    # ---------------------------------------------------------------- discovery
    @staticmethod
    def _discover() -> str:
        tried = []
        for dev in candidate_ports():
            tried.append(dev)
            try:
                s = serial.Serial(dev, 115200, timeout=0.15, write_timeout=0.5)
            except Exception:
                continue
            try:
                time.sleep(0.05)
                s.reset_input_buffer()
                s.write(b'{"op":"ping"}\n')
                deadline = time.time() + 1.0
                while time.time() < deadline:
                    line = s.readline()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except Exception:
                        continue
                    if msg.get("who") == WHO:
                        return dev
            finally:
                s.close()
        raise BoardError(f"no phonehands board found (probed: {tried})")

    # ---------------------------------------------------------------- transport
    def command(self, op: str, timeout: float = 3.0, **kw: Any) -> dict:
        payload = {"op": op}
        payload.update(kw)
        msg = self._roundtrip(op, payload, timeout)
        # The firmware disarms itself after a few seconds of silence. A host that
        # caches "armed" for minutes then sends one op and sees it silently
        # rejected is the classic "it worked, I paused, it stopped working" bug.
        # Re-arm and retry once instead of pretending the op happened.
        if msg.get("err") == "not_armed" and op not in ("ping", "status", "arm"):
            try:
                self.arm(60)
            except Exception:
                return msg
            msg = self._roundtrip(op, payload, timeout)
        return msg

    def _roundtrip(self, op: str, payload: dict, timeout: float) -> dict:
        self.ser.write((json.dumps(payload) + "\n").encode())
        self.ser.flush()
        deadline = time.time() + timeout
        while time.time() < deadline:
            line = self.ser.readline()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            if msg.get("ev"):          # async event, e.g. disarm notice
                continue
            return msg
        raise BoardError(f"no reply to {op!r}")

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass

    def __enter__(self) -> "Board":
        return self

    def __exit__(self, *exc) -> None:
        try:
            self.command("disarm", timeout=1.0)
        except Exception:
            pass
        self.close()

    # ---------------------------------------------------------------- safety
    def arm(self, ttl: int = 120) -> dict:
        self._armed_until = time.time() + ttl
        return self.command("arm", ttl=ttl)

    def disarm(self) -> dict:
        self._armed_until = 0.0
        return self.command("disarm")

    def ensure_armed(self, ttl: int = 6) -> None:
        """Keep the board armed, refreshing well inside the firmware's silence timeout.

        The firmware disarms after 8 s without a command. Arming for minutes at a
        time on the host side only *looks* armed, so refresh every few seconds.
        """
        if time.time() > self._armed_until - 1:
            self.arm(max(3, min(ttl, 8)))

    def status(self) -> dict:
        return self.command("status")

    # ---------------------------------------------------------------- primitives
    def move(self, dx: int, dy: int) -> dict:
        return self.command("move", dx=int(dx), dy=int(dy))

    def home(self) -> dict:
        """Slam the pointer into the top-left corner: the one position we know."""
        return self.command("home")

    def click(self, button: str = "left", count: int = 1) -> dict:
        return self.command("click", button=button, count=int(count))

    def press(self, button: str = "left") -> dict:
        return self.command("press", button=button)

    def release(self) -> dict:
        return self.command("release")

    def scroll(self, dy: int, dx: int = 0) -> dict:
        return self.command("scroll", dy=int(dy), dx=int(dx))

    def swipe(self, dx: int, dy: int, ms: int = 250, hold_ms: int = 0) -> dict:
        return self.command(
            "swipe", timeout=60.0, dx=int(dx), dy=int(dy), ms=int(ms), hold_ms=int(hold_ms)
        )

    def zoom(self, dy: int = -200, ms: int = 300) -> dict:
        """Double-tap and drag vertically (native iOS one-finger zoom in Maps/Safari/Photos)."""
        return self.command("zoom", timeout=15.0, dy=int(dy), ms=int(ms))

    def abs_move(self, x_norm: int, y_norm: int, buttons: int = 0) -> dict:
        """Move absolute pointer to 0..10000 normalized screen coordinates."""
        return self.command("abs_move", x=int(x_norm), y=int(y_norm), buttons=int(buttons))

    def abs_tap(self, x_norm: int, y_norm: int) -> dict:
        """Tap at 0..10000 normalized coordinates via Report ID 4.

        The pacing is load-bearing, measured on iOS 18:

        * Reports sent 15-30 ms apart are coalesced by the BLE connection
          interval. If the *position* coalesces with the *press*, iOS starts the
          touch at the previous location and drags a stroke to the new one.
        * So: settle on the target with the button up, pause, press, hold, then
          release several times, because a single lost release latches the touch
          down and every later move becomes a drag.

        With this timing, taps land within ~1 px of the requested point.
        """
        for _ in range(2):                       # ensure the button is up here
            self.abs_move(x_norm, y_norm, 0)
            time.sleep(0.05)
        time.sleep(0.06)
        self.abs_move(x_norm, y_norm, 1)         # press
        time.sleep(0.13)
        for _ in range(3):                       # redundant releases
            self.abs_move(x_norm, y_norm, 0)
            time.sleep(0.06)
        return {"abs_tapped": [int(x_norm), int(y_norm)]}

    def abs_swipe(self, x0_norm: int, y0_norm: int, x1_norm: int, y1_norm: int,
                  ms: int = 250, hold_ms: int = 0) -> dict:
        """Drag between 0..10000 normalized coordinates with paced reports."""
        for _ in range(2):
            self.abs_move(x0_norm, y0_norm, 0)
            time.sleep(0.05)
        time.sleep(0.06)
        self.abs_move(x0_norm, y0_norm, 1)
        time.sleep(0.09)

        steps = max(6, min(120, int(ms / 16)))
        step_delay = max(0.012, (ms / 1000.0) / steps)
        for i in range(1, steps + 1):
            t = i / steps
            cx = int(round(x0_norm + (x1_norm - x0_norm) * t))
            cy = int(round(y0_norm + (y1_norm - y0_norm) * t))
            self.abs_move(cx, cy, 1)
            time.sleep(step_delay)

        if hold_ms:
            time.sleep(hold_ms / 1000.0)
        for _ in range(3):
            self.abs_move(x1_norm, y1_norm, 0)
            time.sleep(0.06)
        return {"abs_swiped": [[int(x0_norm), int(y0_norm)], [int(x1_norm), int(y1_norm)]], "ms": ms}

    def consumer(self, code: int) -> dict:
        """Send a 16-bit USB Consumer Control usage code (e.g. 0x0040 Menu/Home, 0x00E9 Vol+)."""
        return self.command("consumer", code=int(code))

    def key(
        self,
        code: int | None = None,
        key: str | None = None,
        mods: list[str | int] | None = None,
    ) -> dict:
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = int(code)
        if key is not None:
            kw["key"] = key
        if mods:
            kw["mods"] = mods
        return self.command("key", **kw)

    def keydown(
        self,
        code: int | None = None,
        key: str | None = None,
        mods: list[str | int] | None = None,
    ) -> dict:
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = int(code)
        if key is not None:
            kw["key"] = key
        if mods:
            kw["mods"] = mods
        return self.command("keydown", **kw)

    def keyup(
        self,
        code: int | None = None,
        key: str | None = None,
        mods: list[str | int] | None = None,
    ) -> dict:
        kw: dict[str, Any] = {}
        if code is not None:
            kw["code"] = int(code)
        if key is not None:
            kw["key"] = key
        if mods:
            kw["mods"] = mods
        return self.command("keyup", **kw)

    def type_text(self, text: str) -> dict:
        return self.command("type", text=text, timeout=15.0)

    def panic(self) -> dict:
        self._armed_until = 0.0
        return self.command("panic")

    # ---------------------------------------------------------------- absolute / points
    def move_stepped(self, dx: float, dy: float, calib: dict | None = None) -> dict:
        """Move by sending many equal small reports."""
        calib = calib or load_calib()
        step = max(1, int(calib.get("step", 12)))
        delay = float(calib.get("delay", 0.008))
        remaining_x = float(dx)
        remaining_y = float(dy)
        sent = 0
        while abs(remaining_x) >= 1 or abs(remaining_y) >= 1:
            sx = max(-step, min(step, int(remaining_x)))
            sy = max(-step, min(step, int(remaining_y)))
            if sx == 0 and sy == 0:
                break
            self.move(sx, sy)
            remaining_x -= sx
            remaining_y -= sy
            sent += 1
            if delay:
                time.sleep(delay)
        return {"hid": [round(dx), round(dy)], "reports": sent}

    def move_to(self, x: float, y: float, calib: dict | None = None) -> dict:
        """Move to a screen point, assuming the pointer is at the origin (call home() first)."""
        calib = calib or load_calib()
        if calib.get("pointer_mode") == "absolute":
            nx = _norm_coord(x, calib["screen_w"])
            ny = _norm_coord(y, calib["screen_h"])
            self.abs_move(nx, ny, 0)
            return {"abs": [nx, ny], "hid": [nx, ny]}
        if calib.get("x_scale") and calib.get("y_scale"):
            dx = (x - calib.get("x_off", 0.0)) / calib["x_scale"]
            dy = (y - calib.get("y_off", 0.0)) / calib["y_scale"]
        else:
            dx = x * calib["gain_x"]
            dy = y * calib["gain_y"]
        return self.move_stepped(dx, dy, calib)

    def tap_at(self, x: float, y: float, calib: dict | None = None) -> dict:
        """Tap at (x, y) in iOS points."""
        self.ensure_armed()
        calib = calib or load_calib()
        if calib.get("pointer_mode") == "absolute":
            nx = _norm_coord(x, calib["screen_w"])
            ny = _norm_coord(y, calib["screen_h"])
            self.abs_tap(nx, ny)
            return {"tapped": [x, y], "abs": [nx, ny], "mode": "absolute"}
        self.home()
        moved = self.move_to(x, y, calib)
        if calib["gain_x"] < 0 or calib["gain_y"] < 0:
            raise BoardError("negative gain would be a no-op")
        self.click()
        return {"tapped": [x, y], "hid": moved["hid"], "mode": "relative"}

    def swipe_at(self, x0: float, y0: float, x1: float, y1: float,
                 ms: int = 250, calib: dict | None = None) -> dict:
        """Drag from (x0,y0) to (x1,y1) in iOS points."""
        self.ensure_armed()
        calib = calib or load_calib()
        if calib.get("pointer_mode") == "absolute":
            nx0 = _norm_coord(x0, calib["screen_w"])
            ny0 = _norm_coord(y0, calib["screen_h"])
            nx1 = _norm_coord(x1, calib["screen_w"])
            ny1 = _norm_coord(y1, calib["screen_h"])
            self.abs_swipe(nx0, ny0, nx1, ny1, ms=ms)
            return {"from": [x0, y0], "to": [x1, y1], "abs": [[nx0, ny0], [nx1, ny1]], "mode": "absolute"}
        self.home()
        self.move_to(x0, y0, calib)
        if calib.get("x_scale") and calib.get("y_scale"):
            dx = int(round((x1 - x0) / calib["x_scale"]))
            dy = int(round((y1 - y0) / calib["y_scale"]))
        else:
            dx = int(round((x1 - x0) * calib["gain_x"]))
            dy = int(round((y1 - y0) * calib["gain_y"]))
        self.swipe(dx, dy, ms=ms)
        return {"from": [x0, y0], "to": [x1, y1], "hid": [dx, dy], "mode": "relative"}
