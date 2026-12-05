"""phonehands.cli -- Scrcpy-style command line interface for iPhone mirroring & control.

Examples:
    phonehands                          # Launch UxPlay + interactive mouse/keyboard capture
    phonehands --no-audio               # Mute audio (-a off)
    phonehands -m 1024                  # Max screen height/size (-s WxH)
    phonehands --max-fps 60             # Framerate limit (-fps 60)
    phonehands --always-on-top          # Keep mirror window on top
    phonehands --fullscreen             # Start fullscreen (-fs)
    phonehands --no-control             # Mirror only (do not touch the dongle)
    phonehands --attach                 # Attach input controller to an already-running UxPlay window
    phonehands status                   # Print dongle & BLE connection status JSON
    phonehands flash                    # Flash CircuitPython firmware + libs onto CIRCUITPY drive
    phonehands bundle-firmware          # Package phonehands-circuitpython-bundle.zip
    phonehands mcp                      # Start the MCP stdio server for AI agents
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from typing import Sequence

from . import __version__
from . import board as ph_board
from . import flash as ph_flash
from . import mcp_server as ph_mcp
from . import screen as ph_screen
from . import scrcpy as ph_scrcpy


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="phonehands",
        description=(
            "Scrcpy-style iPhone screen mirroring & keyboard/mouse/AI control "
            "via AirPlay (UxPlay) and a BLE HID dongle."
        ),
    )
    parser.add_argument(
        "-v", "--version", action="version", version=f"phonehands {__version__}"
    )

    # Scrcpy-compatible mirror & control flags on the root command
    parser.add_argument(
        "--no-audio",
        action="store_true",
        help="Disable audio forwarding (passes `-a off` to UxPlay).",
    )
    parser.add_argument(
        "-m",
        "--max-size",
        metavar="N",
        help="Limit video resolution (e.g. `1024` or `540x1170`, passes `-s` to UxPlay).",
    )
    parser.add_argument(
        "--max-fps",
        type=int,
        metavar="FPS",
        help="Limit streaming frame rate (passes `-fps` to UxPlay, e.g. 30 or 60).",
    )
    parser.add_argument(
        "-f",
        "--fullscreen",
        action="store_true",
        help="Start in fullscreen mode (passes `-fs` to UxPlay).",
    )
    parser.add_argument(
        "--always-on-top",
        action="store_true",
        help="Keep the AirPlay mirror window always on top.",
    )
    parser.add_argument(
        "--window-title",
        metavar="TITLE",
        help="Set a custom title for the mirror window.",
    )
    parser.add_argument(
        "-n",
        "--server-name",
        default="PhoneHands",
        help="AirPlay receiver name shown on the iPhone (default: PhoneHands).",
    )
    parser.add_argument(
        "--pin",
        type=int,
        nargs="?",
        const=0,
        help="Require a 4-digit AirPlay PIN on connect (optional fixed code).",
    )
    parser.add_argument(
        "--no-control",
        action="store_true",
        help="Disable mouse/keyboard control (mirror video only).",
    )
    parser.add_argument(
        "--attach",
        action="store_true",
        help="Attach controller to an already-running UxPlay window without spawning UxPlay.",
    )
    parser.add_argument(
        "--pointer-mode",
        choices=("relative", "absolute"),
        default="relative",
        help=(
            "Mouse mode: 'relative' (lock cursor inside window, 60Hz delta stream; press F6 to toggle) "
            "or 'absolute' (1:1 normalized window click/drag)."
        ),
    )
    parser.add_argument(
        "--sensitivity",
        type=float,
        default=1.0,
        help="Relative mouse sensitivity multiplier (default: 1.0).",
    )
    parser.add_argument(
        "--port",
        metavar="COMx",
        help="Explicit serial port for the PhoneHands dongle (auto-discovered by handshake if omitted).",
    )
    parser.add_argument(
        "--uxplay-path",
        metavar="PATH",
        help="Path to the uxplay executable.",
    )

    sub = parser.add_subparsers(dest="subcommand")

    # phonehands status
    p_status = sub.add_parser("status", help="Check PhoneHands dongle and BLE connection status.")
    p_status.add_argument("--port", help="Explicit serial port.")

    # phonehands flash
    p_flash = sub.add_parser(
        "flash",
        help="Copy CircuitPython firmware (boot.py, code.py, lib/) onto the CIRCUITPY drive.",
    )
    p_flash.add_argument(
        "--drive",
        help="Explicit drive path (e.g. E:\\). Auto-detected if omitted.",
    )
    p_flash.add_argument(
        "--mode",
        choices=("composite", "mouse", "keyboard"),
        default="composite",
        help="HID personality in settings.toml (default: composite).",
    )
    p_flash.add_argument(
        "--abs",
        dest="abs_kind",
        choices=("mouse", "digitizer", "off"),
        default="off",
        help=(
            "How Report ID 4 describes the absolute pointer: 'off' (default; no Report ID 4, "
            "normal mouse behaviour), 'mouse' (Generic Desktop absolute axes, exact taps but no "
            "drag), or 'digitizer' (Touch Screen with tip switch)."
        ),
    )
    p_flash.add_argument(
        "--no-lib",
        action="store_true",
        help="Skip copying lib/ (only update boot.py and code.py).",
    )

    # phonehands bundle-firmware
    p_bundle = sub.add_parser(
        "bundle-firmware",
        help="Create a distributable drag-and-drop zip bundle of the CircuitPython firmware.",
    )
    p_bundle.add_argument(
        "-o",
        "--output",
        default="dist/phonehands-circuitpython-bundle.zip",
        help="Output zip file path.",
    )

    # phonehands screenshot
    p_shot = sub.add_parser("screenshot", help="Capture a PNG screenshot from the mirror window.")
    p_shot.add_argument(
        "-o", "--output", default="screenshot.png", help="Output PNG file path."
    )

    # phonehands mcp
    sub.add_parser("mcp", help="Run the stdio MCP server for AI agents.")

    # phonehands doctor
    p_doc = sub.add_parser(
        "doctor",
        help="Check the whole setup: dongle, BLE, UxPlay, mirror window, calibration.",
    )
    p_doc.add_argument("--port", help="Explicit serial port.")

    # phonehands selftest
    p_self = sub.add_parser(
        "selftest",
        help="Exercise the firmware protocol without pressing anything on the phone.",
    )
    p_self.add_argument("--port", help="Explicit serial port.")

    # phonehands abs-probe
    p_abs = sub.add_parser(
        "abs-probe",
        help="Measure whether iOS honours absolute taps, and how far off they land.",
    )
    p_abs.add_argument("--port", help="Explicit serial port.")
    p_abs.add_argument(
        "--settle",
        type=float,
        default=1.8,
        help="Seconds to wait for AirPlay to show each tap (default 1.8).",
    )
    p_abs.add_argument(
        "--threshold",
        type=int,
        default=60,
        help="Brightness delta that counts as new ink (default 60).",
    )
    p_abs.add_argument(
        "--keep",
        action="store_true",
        help="Keep the probe screenshots for inspection.",
    )

    # Scriptable one-shot input commands
    p_tap = sub.add_parser("tap", help="Tap a screen point (iOS points).")
    p_tap.add_argument("x", type=float)
    p_tap.add_argument("y", type=float)
    p_tap.add_argument("--mode", choices=("relative", "absolute"))
    p_tap.add_argument("--port")

    p_swipe = sub.add_parser("swipe", help="Drag between two screen points.")
    p_swipe.add_argument("x0", type=float)
    p_swipe.add_argument("y0", type=float)
    p_swipe.add_argument("x1", type=float)
    p_swipe.add_argument("y1", type=float)
    p_swipe.add_argument("--ms", type=int, default=250)
    p_swipe.add_argument("--mode", choices=("relative", "absolute"))
    p_swipe.add_argument("--port")

    p_type = sub.add_parser("type", help="Type text into the focused field.")
    p_type.add_argument("text")
    p_type.add_argument("--port")

    p_key = sub.add_parser("key", help="Press a key, e.g. `key enter` or `key h --mods cmd`.")
    p_key.add_argument("key")
    p_key.add_argument(
        "--mods",
        default="",
        help="Comma-separated modifiers: cmd,ctrl,shift,alt",
    )
    p_key.add_argument("--port")

    p_press = sub.add_parser("press", help="Convenience buttons: home, volume_up, volume_down, lock.")
    p_press.add_argument("action", choices=("home", "volume_up", "volume_down", "mute", "lock", "play_pause"))
    p_press.add_argument("--port")

    p_zoom = sub.add_parser("zoom", help="Zoom in (--in) or out (--out).")
    group = p_zoom.add_mutually_exclusive_group()
    group.add_argument("--in", dest="zoom_in", action="store_true", help="Zoom in (default).")
    group.add_argument("--out", dest="zoom_out", action="store_true", help="Zoom out.")
    p_zoom.add_argument("--ms", type=int, default=300)
    p_zoom.add_argument("--port")

    p_scroll = sub.add_parser("scroll", help="Scroll the current view (negative = up).")
    p_scroll.add_argument("dy", type=int)
    p_scroll.add_argument("--port")

    return parser


def _doctor(port: str | None) -> int:
    """Report on every link in the chain, so setup problems are obvious."""
    import importlib

    ok = True
    report: dict[str, object] = {}

    for mod in ("serial", "PIL", "numpy"):
        try:
            importlib.import_module(mod)
            report[mod] = "ok"
        except Exception as exc:
            report[mod] = f"missing ({exc})"
            ok = False

    try:
        import windows_capture  # noqa: F401
        report["windows_capture"] = "ok"
    except Exception as exc:
        report["windows_capture"] = f"missing ({exc}) — screenshots unavailable"
        ok = False

    try:
        uxplay = ph_scrcpy.find_uxplay_binary(None)
        report["uxplay"] = uxplay
    except Exception as exc:
        report["uxplay"] = f"not found ({exc})"
        ok = False

    try:
        b = ph_board.Board(port=port)
        try:
            info = b.status()
        finally:
            b.close()
        report["dongle"] = {
            "port": b.port,
            "fw": info.get("fw"),
            "mode": info.get("mode"),
            "abs": info.get("abs"),
            "ble_connected": info.get("ble"),
        }
        if not info.get("ble"):
            report["ble_hint"] = "Board is not connected to the phone: pair PhoneHands in Bluetooth settings."
            ok = False
    except Exception as exc:
        report["dongle"] = f"not found ({exc})"
        ok = False

    calib = ph_board.load_calib()
    report["calibration"] = {
        "path": ph_board.CALIB_PATH,
        "pointer_mode": calib.get("pointer_mode"),
        "screen": [calib["screen_w"], calib["screen_h"]],
    }

    win = ph_screen.find_window()
    if win is None:
        report["mirror_window"] = "not found — start Screen Mirroring on the phone"
    else:
        hwnd, title, rect = win
        client = ph_screen.client_rect_screen(hwnd)
        report["mirror_window"] = {
            "title": title,
            "window": rect,
            "client": client,
        }

    print(json.dumps(report, indent=2))
    print("doctor:", "all good" if ok else "problems found (see above)")
    return 0 if ok else 1


def _one_shot(args) -> int:
    """Run a single input action without the interactive controller."""
    mods = [m.strip() for m in (getattr(args, "mods", "") or "").split(",") if m.strip()]
    try:
        with ph_board.Board(port=getattr(args, "port", None)) as b:
            b.arm(120)
            calib = ph_board.load_calib()
            mode = getattr(args, "mode", None)
            if mode:
                calib["pointer_mode"] = mode

            if args.subcommand == "tap":
                result = b.tap_at(args.x, args.y, calib=calib)
            elif args.subcommand == "swipe":
                result = b.swipe_at(args.x0, args.y0, args.x1, args.y1, ms=args.ms, calib=calib)
            elif args.subcommand == "type":
                result = b.type_text(args.text)
            elif args.subcommand == "key":
                result = b.key(key=args.key, mods=mods or None)
            elif args.subcommand == "press":
                codes = {
                    "home": 0x0040,
                    "volume_up": 0x00E9,
                    "volume_down": 0x00EA,
                    "mute": 0x00E2,
                    "lock": 0x0030,
                    "play_pause": 0x00CD,
                }
                result = b.consumer(codes[args.action])
            elif args.subcommand == "zoom":
                result = b.zoom(dy=200 if getattr(args, "zoom_out", False) else -200, ms=args.ms)
            elif args.subcommand == "scroll":
                result = b.scroll(dy=args.dy)
            else:  # pragma: no cover - argparse prevents this
                raise ValueError(args.subcommand)

            b.disarm()
        print(json.dumps(result, default=str))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1


def _selftest(port: str | None) -> int:
    """Exercise the firmware protocol using only non-destructive operations.

    Nothing here clicks, types or scrolls: it verifies that the board answers,
    arms, moves its (invisible) pointer, accepts an absolute report and disarms.
    """
    steps: list[tuple[str, dict]] = []
    failures = 0

    try:
        with ph_board.Board(port=port) as b:
            def step(label: str, fn) -> None:
                nonlocal failures
                try:
                    result = fn()
                    ok = bool(result.get("ok", True)) if isinstance(result, dict) else True
                    if not ok:
                        failures += 1
                    steps.append(
                        {"step": label, "ok": ok, "reply": result}
                    )
                except Exception as exc:
                    failures += 1
                    steps.append({"step": label, "ok": False, "error": str(exc)})

            step("ping", lambda: b.command("ping"))
            step("arm", lambda: b.arm(30))
            step("move 0,0", lambda: b.move(0, 0))
            step("abs_move 5000,5000", lambda: b.abs_move(5000, 5000))
            step("abs_move 0,0", lambda: b.abs_move(0, 0))
            step("home", lambda: b.home())
            step("disarm", lambda: b.disarm())
            step("panic", lambda: b.panic())
            steps.append(
                {
                    "step": "firmware",
                    "ok": True,
                    "info": {
                        "port": b.port,
                        "fw": b.info.get("fw"),
                        "mode": b.info.get("mode"),
                        "ble": b.info.get("ble"),
                    },
                }
            )
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps({"steps": steps, "failures": failures}, indent=2))
    print("selftest:", "ok" if failures == 0 else f"{failures} failure(s)")
    return 0 if failures == 0 else 1


def _abs_probe(port: str | None, settle: float, threshold: int, keep: bool) -> int:
    """Tap known normalized points and measure where the ink actually appears.

    The AssistiveTouch pointer fades faster than AirPlay can carry it, so the
    pointer itself cannot be found in a screenshot. Ink does not fade: each tap
    leaves a mark, and the centroid of the new ink gives the real landing point.
    A large, consistent error means iOS is not honouring the absolute report.
    """
    import shutil as _shutil
    import tempfile

    import numpy as np
    from PIL import Image

    targets = [(0.25, 0.30), (0.50, 0.50), (0.75, 0.70)]
    workdir = tempfile.mkdtemp(prefix="phonehands-absprobe-")
    results: list[dict] = []
    honoured = 0
    abs_kind = None

    try:
        calib = ph_board.load_calib()
        with ph_board.Board(port=port) as b:
            abs_kind = b.info.get("abs")
            b.arm(300)
            try:
                prev_path = ph_screen.grab(os.path.join(workdir, "p0.png"))
                for i, (fx, fy) in enumerate(targets, start=1):
                    want_x = round(fx * calib["screen_w"], 1)
                    want_y = round(fy * calib["screen_h"], 1)
                    b.abs_tap(int(round(fx * 10000)), int(round(fy * 10000)))
                    time.sleep(settle)
                    shot = ph_screen.grab(os.path.join(workdir, f"p{i}.png"))

                    a = np.asarray(Image.open(prev_path).convert("L")).astype(np.int16)
                    c = np.asarray(Image.open(shot).convert("L")).astype(np.int16)
                    if a.shape != c.shape:
                        raise RuntimeError(f"frame size changed: {a.shape} vs {c.shape}")
                    d = c - a
                    d[:70, :] = 0                       # title bar and status bar
                    ys, xs = np.nonzero(d > threshold)
                    entry: dict = {"asked_points": [want_x, want_y]}
                    if xs.size < 20:
                        entry["landed_points"] = None
                        entry["error"] = "no ink appeared (nothing was drawn, or AirPlay lagged)"
                    else:
                        img = Image.open(shot)
                        w, h = img.size
                        img.close()
                        sx = w / calib["screen_w"]
                        sy = (h - 26) / calib["screen_h"]
                        got_x = float(xs.mean()) / sx
                        got_y = (float(ys.mean()) - 26) / sy
                        err_x = got_x - want_x
                        err_y = got_y - want_y
                        within = abs(err_x) <= 20 and abs(err_y) <= 20
                        if within:
                            honoured += 1
                        entry["landed_points"] = [round(got_x, 1), round(got_y, 1)]
                        entry["error_points"] = [round(err_x, 1), round(err_y, 1)]
                        entry["within_20pt"] = within
                    results.append(entry)
                    prev_path = shot
            finally:
                try:
                    b.disarm()
                except Exception:
                    pass
    finally:
        if not keep:
            _shutil.rmtree(workdir, ignore_errors=True)
        else:
            print(f"screenshots kept in {workdir}", file=sys.stderr)

    verdict = (
        "absolute pointer works"
        if honoured == len(targets)
        else ("absolute pointer is being ignored or reinterpreted" if honoured == 0 else "mixed")
    )
    print(
        json.dumps(
            {
                "abs_flavour": abs_kind,
                "screen": [calib["screen_w"], calib["screen_h"]],
                "probes": results,
                "honoured": honoured,
                "verdict": verdict,
                "next": (
                    "keep pointer_mode=absolute"
                    if honoured == len(targets)
                    else "try `phonehands flash --abs digitizer` and re-pair, "
                    "or set pointer_mode=relative"
                ),
            },
            indent=2,
        )
    )
    return 0 if honoured == len(targets) else 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.subcommand == "mcp":
        ph_mcp.main()
        return 0

    if args.subcommand == "status":
        try:
            with ph_board.Board(port=args.port) as b:
                print(json.dumps({"port": b.port, "info": b.info}, indent=2))
            return 0
        except Exception as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
            return 1

    if args.subcommand == "flash":
        try:
            res = ph_flash.flash_board(
                drive=args.drive,
                mode=args.mode,
                include_lib=not args.no_lib,
                abs_kind=getattr(args, "abs_kind", "mouse"),
            )
            print(json.dumps(res, indent=2))
            return 0
        except Exception as exc:
            print(f"Error flashing board: {exc}", file=sys.stderr)
            return 1

    if args.subcommand == "bundle-firmware":
        out = ph_flash.build_firmware_bundle(args.output)
        print(f"Created firmware bundle: {out}")
        return 0

    if args.subcommand == "screenshot":
        path = ph_screen.grab(args.output)
        print(path)
        return 0

    if args.subcommand == "doctor":
        return _doctor(args.port)

    if args.subcommand == "selftest":
        return _selftest(args.port)

    if args.subcommand == "abs-probe":
        return _abs_probe(args.port, args.settle, args.threshold, args.keep)

    if args.subcommand in ("tap", "swipe", "type", "key", "press", "zoom", "scroll"):
        return _one_shot(args)

    # Default interactive scrcpy-like session
    uxplay_proc: subprocess.Popen | None = None
    if not args.attach:
        uxplay_bin = ph_scrcpy.find_uxplay_binary(args.uxplay_path)
        cmd = ph_scrcpy.build_uxplay_args(
            uxplay_bin,
            server_name=args.server_name,
            max_size=args.max_size,
            max_fps=args.max_fps,
            no_audio=args.no_audio,
            fullscreen=args.fullscreen,
            pin=args.pin,
        )
        print(f"[phonehands] Starting AirPlay receiver: {' '.join(cmd)}")
        uxplay_proc = subprocess.Popen(cmd)

    board_inst: ph_board.Board | None = None
    if not args.no_control:
        try:
            board_inst = ph_board.Board(port=args.port)
            print(
                f"[phonehands] Connected to dongle on {board_inst.port} "
                f"(fw={board_inst.info.get('fw')}, ble={board_inst.info.get('ble')})"
            )
        except Exception as exc:
            print(
                f"[phonehands] Warning: dongle not available ({exc}). Running in mirror-only mode.",
                file=sys.stderr,
            )
            args.no_control = True

    controller = ph_scrcpy.ScrcpyController(
        board=board_inst,
        window_pattern=args.window_title or ph_screen.DEFAULT_TITLE_RE,
        pointer_mode=args.pointer_mode,
        always_on_top=args.always_on_top,
        window_title=args.window_title,
        sensitivity=args.sensitivity,
        no_control=args.no_control,
    )
    try:
        controller.run(uxplay_proc=uxplay_proc)
    finally:
        if board_inst is not None:
            board_inst.close()
        if uxplay_proc is not None and uxplay_proc.poll() is None:
            uxplay_proc.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
