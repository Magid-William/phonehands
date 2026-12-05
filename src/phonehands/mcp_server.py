#!/usr/bin/env python
"""phonehands.mcp_server -- dependency-free stdio JSON-RPC MCP server for AI agents.

Exposes the dongle and AirPlay screen mirror as tools an agent can call.
Every mutating tool arms the board for the duration of that one call and disarms
on the way out, so the phone is never controllable between tool calls.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import traceback

from . import __version__
from . import board as ph
from . import screen

PROTOCOL = "2025-06-18"


# ---------------------------------------------------------------- board plumbing
def _open() -> ph.Board:
    """Open the dongle.

    The serial port is opened per call and closed again, so `phonehands` on the
    command line keeps working while an agent session is alive. Holding the port
    open between tool calls would lock every other tool out of it.
    """
    return ph.Board()


def _with_board(fn, ttl: int = 120):
    """Open, optionally arm, act, disarm, close. Retries once on a stale handle."""
    last: Exception | None = None
    for _ in (1, 2):
        b = None
        try:
            b = _open()
            if ttl:
                b.arm(ttl)
            return fn(b)
        except Exception as exc:
            last = exc
        finally:
            if b is not None:
                try:
                    b.disarm()
                except Exception:
                    pass
                b.close()
    raise ph.BoardError(f"board call failed: {last}")


def _run_mutating(fn):
    """Arm, act, disarm."""
    return _with_board(fn, ttl=120)


# ---------------------------------------------------------------- tool schemas
def tool(name, desc, schema, required=None):
    return {
        "name": name,
        "description": desc,
        "inputSchema": {
            "type": "object",
            "properties": schema,
            "required": required or [],
        },
    }


TOOLS = [
    tool(
        "phone_status",
        "Connection state of the phone-control dongle (BLE link, armed state, firmware).",
        {},
    ),
    tool(
        "phone_tap",
        "Tap a point on the iPhone screen. Coordinates are iOS points, origin top-left.",
        {
            "x": {"type": "number", "description": "x in iOS points"},
            "y": {"type": "number", "description": "y in iOS points"},
            "mode": {
                "type": "string",
                "description": "optional override: 'relative' or 'absolute'",
            },
        },
        ["x", "y"],
    ),
    tool(
        "phone_swipe",
        "Drag from one screen point to another (swipes, scrolling, the bottom-edge Home gesture).",
        {
            "x0": {"type": "number"},
            "y0": {"type": "number"},
            "x1": {"type": "number"},
            "y1": {"type": "number"},
            "ms": {"type": "integer", "description": "duration in ms, 60-2000", "default": 250},
            "mode": {
                "type": "string",
                "description": "optional override: 'relative' or 'absolute'",
            },
        },
        ["x0", "y0", "x1", "y1"],
    ),
    tool(
        "phone_zoom",
        "Zoom in or out on the current view using a double-tap-and-drag gesture. "
        "Negative dy (e.g. -200) zooms in; positive dy (e.g. 200) zooms out.",
        {
            "dy": {"type": "integer", "default": -200},
            "ms": {"type": "integer", "default": 300},
        },
    ),
    tool(
        "phone_type",
        "Type text into the focused field using the HID keyboard (US layout, ASCII only).",
        {"text": {"type": "string"}},
        ["text"],
    ),
    tool(
        "phone_key",
        "Press a single key or key combination (e.g. key='space', mods=['cmd'] for Spotlight; "
        "key='h', mods=['cmd'] for Home; or tab/enter/arrows for Full Keyboard Access).",
        {
            "key": {"type": "string"},
            "mods": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional modifiers: cmd, ctrl, shift, alt/option",
            },
        },
        ["key"],
    ),
    tool(
        "phone_consumer",
        "Send a Consumer Control HID button: 'home' (0x0040), 'volume_up' (0x00E9), "
        "'volume_down' (0x00EA), 'mute' (0x00E2), 'play_pause' (0x00CD), 'lock' (0x0030), "
        "or an integer usage code.",
        {"action": {"type": "string"}},
        ["action"],
    ),
    tool(
        "phone_home_gesture",
        "Go to the iPhone Home Screen: sends Consumer Control Home (or bottom-edge flick).",
        {
            "method": {
                "type": "string",
                "description": "'consumer' (default), 'keyboard' (Cmd+H), or 'gesture' (bottom flick)",
                "default": "consumer",
            },
            "screen_h": {"type": "number", "default": 896},
            "screen_w": {"type": "number", "default": 414},
        },
    ),
    tool(
        "phone_scroll",
        "Scroll the current view: positive dy scrolls content up (finger moves up).",
        {
            "dy": {"type": "integer"},
            "x": {"type": "number", "default": 207},
            "y": {"type": "number", "default": 448},
        },
        ["dy"],
    ),
    tool(
        "phone_panic",
        "Release every key and button and disarm immediately.",
        {},
    ),
    tool(
        "phone_calibration",
        "Read or set calibration parameters (gain_x, gain_y, pointer_mode).",
        {
            "gain_x": {"type": "number"},
            "gain_y": {"type": "number"},
            "pointer_mode": {
                "type": "string",
                "description": "'relative' or 'absolute'",
            },
        },
    ),
    tool(
        "phone_move",
        "Move the pointer a relative distance without clicking (HID units).",
        {"dx": {"type": "integer"}, "dy": {"type": "integer"}},
        ["dx", "dy"],
    ),
    tool(
        "phone_home",
        "Park the pointer in the top-left corner without clicking. Call before any relative move.",
        {},
    ),
    tool(
        "phone_look",
        "Screenshot the mirrored phone screen to a PNG and return its path.",
        {"out": {"type": "string", "description": "optional output path"}},
    ),
    tool(
        "phone_flick",
        "Fast relative flick without homing (system gestures need velocity). "
        "corner: tl|bl|br slams the pointer there first for an exact start.",
        {
            "dx": {"type": "integer"},
            "dy": {"type": "integer"},
            "ms": {"type": "integer", "default": 120},
            "corner": {"type": "string"},
        },
    ),
    tool(
        "phone_calibrate",
        "Measure the pointer gain from the mirror (moves the pointer, takes screenshots, "
        "writes calib.json). Run this whenever AssistiveTouch pointer speed changes.",
        {},
    ),
    tool(
        "phone_rectangle",
        "Draw a rectangle with the pointer: continuous motion, no clicks. "
        "Useful as a visual test that the pointer is alive and smooth.",
        {
            "w": {"type": "integer", "default": 300},
            "h": {"type": "integer", "default": 300},
            "step": {"type": "integer", "default": 6},
            "delay_ms": {"type": "integer", "default": 8},
            "loops": {"type": "integer", "default": 2},
        },
    ),
]

KEY_CODES = {
    "enter": 0x28, "return": 0x28, "space": 0x2C, "tab": 0x2B,
    "backspace": 0x2A, "delete": 0x2A, "escape": 0x29, "esc": 0x29,
    "up": 0x52, "down": 0x51, "left": 0x50, "right": 0x4F,
    "home": 0x4A, "pageup": 0x4B, "pagedown": 0x4E, "end": 0x4D,
}

CONSUMER_ACTIONS = {
    "home": 0x0040,          # Menu / iOS Home
    "menu": 0x0040,
    "power": 0x0030,         # Lock screen
    "lock": 0x0030,
    "search": 0x0221,        # AC Search / Spotlight
    "spotlight": 0x0221,
    "volume_up": 0x00E9,
    "vol_up": 0x00E9,
    "volume_down": 0x00EA,
    "vol_down": 0x00EA,
    "mute": 0x00E2,
    "play_pause": 0x00CD,
    "next_track": 0x00B5,
    "prev_track": 0x00B6,
}


# ---------------------------------------------------------------- calibration
TITLE_BAR = 26   # pixels of window frame above the video
PROBE = 240      # HID units used for each measurement move


def _calibrate():
    """Fit requested-HID -> actual-screen-points from the ink itself."""
    import numpy as np
    from PIL import Image

    b = _open()
    calib = ph.load_calib()
    # Probe frames are scratch data, not configuration: keep them out of the
    # calibration directory and delete them afterwards.
    here = tempfile.mkdtemp(prefix="phonehands-cal-")
    probes = [(120, 250), (300, 250), (210, 600)]
    landings = []

    def centroid(path_a, path_b):
        a = np.asarray(Image.open(path_a).convert("L")).astype(np.int16)
        c = np.asarray(Image.open(path_b).convert("L")).astype(np.int16)
        if a.shape != c.shape:
            raise RuntimeError(f"frame size changed: {a.shape} vs {c.shape}")
        d = c - a
        d[:70, :] = 0
        ys, xs = np.nonzero(d > 60)
        if xs.size < 40:
            raise RuntimeError(f"probe mark not found (brightest delta {int(d.max())})")
        return float(xs.mean()), float(ys.mean())

    b.arm(300)
    try:
        prev = screen.grab(os.path.join(here, "cal_0.png"))
        for i, (hx, hy) in enumerate(probes):
            b.home()
            b.move_stepped(hx, hy)
            b.swipe(30, 0, ms=200)
            time.sleep(1.6)
            shot = screen.grab(os.path.join(here, f"cal_{i + 1}.png"))
            landings.append(centroid(prev, shot))
            prev = shot
    finally:
        try:
            b.disarm()
        except Exception:
            pass
        # _calibrate opens the port itself, so it must close it too: leaving the
        # handle open would block every CLI command until the server exits.
        try:
            b.close()
        except Exception:
            pass

    img = Image.open(prev)
    w, h = img.size
    sx = w / calib["screen_w"]
    sy = (h - TITLE_BAR) / calib["screen_h"]
    pts = [(px / sx, (py - TITLE_BAR) / sy) for px, py in landings]
    img.close()

    (hx1, hy1), (hx2, _hy2), (_hx3, hy3) = probes
    (px1, py1), (px2, _py2), (_px3, py3) = pts

    x_scale = (px2 - px1) / (hx2 - hx1)
    x_off = px1 - x_scale * hx1
    y_scale = (py3 - py1) / (hy3 - hy1)
    y_off = py1 - y_scale * hy1

    calib["x_scale"] = round(x_scale, 5)
    calib["y_scale"] = round(y_scale, 5)
    calib["x_off"] = round(x_off, 3)
    calib["y_off"] = round(y_off, 3)
    ph.save_calib(calib)

    try:
        shutil.rmtree(here, ignore_errors=True)
    except Exception:
        pass

    return {
        "frame": [w, h],
        "probes_hid": probes,
        "landed_points": [[round(a, 1), round(b_, 1)] for a, b_ in pts],
        "x_scale_points_per_hid": calib["x_scale"],
        "y_scale_points_per_hid": calib["y_scale"],
        "x_off": calib["x_off"],
        "y_off": calib["y_off"],
    }


# ---------------------------------------------------------------- tool bodies
def call_tool(name: str, args: dict) -> dict:
    if name == "phone_status":
        return _with_board(lambda b: b.status(), ttl=0)

    if name == "phone_tap":
        calib = ph.load_calib()
        if args.get("mode") in ("relative", "absolute"):
            calib["pointer_mode"] = args["mode"]
        return _run_mutating(lambda b: b.tap_at(float(args["x"]), float(args["y"]), calib=calib))

    if name == "phone_swipe":
        calib = ph.load_calib()
        if args.get("mode") in ("relative", "absolute"):
            calib["pointer_mode"] = args["mode"]
        return _run_mutating(
            lambda b: b.swipe_at(
                float(args["x0"]),
                float(args["y0"]),
                float(args["x1"]),
                float(args["y1"]),
                ms=int(args.get("ms", 250)),
                calib=calib,
            )
        )

    if name == "phone_zoom":
        dy = int(args.get("dy", -200))
        ms = int(args.get("ms", 300))
        return _run_mutating(lambda b: b.zoom(dy=dy, ms=ms))

    if name == "phone_type":
        return _run_mutating(lambda b: b.type_text(str(args["text"])))

    if name == "phone_key":
        raw = str(args["key"])
        mods = args.get("mods") or []
        code = KEY_CODES.get(raw.lower())
        return _run_mutating(
            lambda b: b.key(code=code, key=None if code else raw, mods=mods)
        )

    if name == "phone_consumer":
        raw = str(args["action"]).strip().lower()
        code = CONSUMER_ACTIONS.get(raw)
        if code is None:
            code = int(raw, 0)
        return _run_mutating(lambda b: b.consumer(code))

    if name == "phone_home_gesture":
        method = str(args.get("method", "consumer")).lower()
        if method == "consumer":
            return _run_mutating(lambda b: b.consumer(0x0040))
        if method == "keyboard":
            return _run_mutating(lambda b: b.key(key="h", mods=["gui"]))

        def _home(b):
            b.home()
            b.move(6000, 6000)
            time.sleep(0.05)
            b.swipe(0, -700, ms=120)
            return {"home": True, "method": "gesture"}

        return _run_mutating(_home)

    if name == "phone_flick":
        dx = int(args.get("dx", 0))
        dy = int(args.get("dy", 0))
        ms = max(30, min(600, int(args.get("ms", 120))))
        corner = args.get("corner")

        def _flick(b):
            if corner in ("bl", "br"):
                b.home()
                b.move(6000, 6000)
            elif corner == "tl":
                b.home()
            time.sleep(0.05)
            return b.swipe(dx, dy, ms=ms)

        return _run_mutating(_flick)

    if name == "phone_scroll":
        def _scroll(b):
            calib = ph.load_calib()
            if "x" in args or "y" in args:
                b.home()
                b.move_to(float(args.get("x", 207)), float(args.get("y", 448)), calib)
            return b.scroll(int(args.get("dy", 0)))

        return _run_mutating(_scroll)

    if name == "phone_panic":
        return _with_board(lambda b: b.panic(), ttl=0)

    if name == "phone_calibration":
        calib = ph.load_calib()
        changed = False
        for k in ("gain_x", "gain_y"):
            if k in args and args[k] is not None:
                calib[k] = float(args[k])
                changed = True
        if args.get("pointer_mode") in ("relative", "absolute"):
            calib["pointer_mode"] = args["pointer_mode"]
            changed = True
        if changed:
            ph.save_calib(calib)
        return calib

    if name == "phone_move":
        return _run_mutating(lambda b: b.move(int(args["dx"]), int(args["dy"])))

    if name == "phone_rectangle":
        w = int(args.get("w", 300))
        h = int(args.get("h", 300))
        step = max(1, min(30, int(args.get("step", 6))))
        delay = max(0, min(50, int(args.get("delay_ms", 8)))) / 1000.0
        loops = max(1, min(5, int(args.get("loops", 2))))

        def _rect(b):
            b.home()

            def seg(dir_x, dir_y, dist):
                n = max(1, int(round(dist / step)))
                per = dist / n
                ax = ay = 0.0
                for _ in range(n):
                    ax += dir_x * per
                    ay += dir_y * per
                    ix, iy = int(round(ax)), int(round(ay))
                    if ix or iy:
                        b.move(ix, iy)
                        ax -= ix
                        ay -= iy
                    if delay:
                        time.sleep(delay)

            for _ in range(loops):
                seg(1, 0, w)
                seg(0, 1, h)
                seg(-1, 0, w)
                seg(0, -1, h)
            return {"rect": [w, h], "loops": loops, "step": step}

        return _run_mutating(_rect)

    if name == "phone_home":
        return _run_mutating(lambda b: b.home())

    if name == "phone_look":
        here = os.path.dirname(os.path.abspath(ph.CALIB_PATH))
        out = args.get("out") or os.path.join(here, "look.png")
        path = screen.grab(out)
        from PIL import Image

        w, h = Image.open(path).size
        return {"path": path, "w": w, "h": h}

    if name == "phone_calibrate":
        return _calibrate()

    raise ValueError(f"unknown tool {name}")


# ---------------------------------------------------------------- transport
def reply(msg_id, result=None, error=None):
    out = {"jsonrpc": "2.0", "id": msg_id}
    if error is not None:
        out["error"] = error
    else:
        out["result"] = result
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()


def handle(req: dict) -> None:
    method = req.get("method")
    msg_id = req.get("id")

    if method == "initialize":
        reply(
            msg_id,
            {
                "protocolVersion": PROTOCOL,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "phonehands", "version": __version__},
            },
        )
        return

    if method in ("notifications/initialized", "initialized"):
        return

    if method == "ping":
        reply(msg_id, {})
        return

    if method == "tools/list":
        reply(msg_id, {"tools": TOOLS})
        return

    if method == "tools/call":
        params = req.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            result = call_tool(name, args)
            text = json.dumps(result, default=str)
            reply(msg_id, {"content": [{"type": "text", "text": text}], "isError": False})
        except Exception as exc:
            reply(
                msg_id,
                {
                    "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                    "isError": True,
                },
            )
        return

    if msg_id is not None:
        reply(msg_id, error={"code": -32601, "message": f"method not found: {method}"})


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        try:
            handle(req)
        except Exception:
            traceback.print_exc(file=sys.stderr)


if __name__ == "__main__":
    main()
