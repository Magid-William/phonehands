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

    return parser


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
