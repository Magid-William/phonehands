"""Unit tests for PhoneHands CLI, UxPlay argument builder, firmware bundler, and MCP schemas.

Works with both `python -m unittest` (stdlib) and `pytest`.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from phonehands import __version__
from phonehands.board import _norm_coord
from phonehands.cli import build_parser
from phonehands.flash import build_firmware_bundle
from phonehands.mcp_server import CONSUMER_ACTIONS, TOOLS
from phonehands.scrcpy import VK_TO_HID, build_uxplay_args


class TestPhoneHands(unittest.TestCase):
    def test_version(self):
        self.assertEqual(__version__, "0.2.1")

    def test_norm_coord(self):
        self.assertEqual(_norm_coord(0, 414), 0)
        self.assertEqual(_norm_coord(207, 414), 5000)
        self.assertEqual(_norm_coord(414, 414), 10000)
        self.assertEqual(_norm_coord(500, 414), 10000)
        self.assertEqual(_norm_coord(-10, 414), 0)

    def test_build_uxplay_args(self):
        cmd = build_uxplay_args(
            "uxplay-windows.exe",
            server_name="MyPhone",
            max_size=1024,
            max_fps=60,
            no_audio=True,
            fullscreen=True,
            pin=1234,
        )
        self.assertEqual(
            cmd,
            [
                "uxplay-windows.exe",
                "-n",
                "MyPhone",
                "-a",
                "off",
                "-fps",
                "60",
                "-s",
                "576x1024",
                "-fs",
                "-pin",
                "1234",
            ],
        )

    def test_build_uxplay_args_explicit_wxh(self):
        cmd = build_uxplay_args("uxplay", max_size="500x1000")
        self.assertIn("-s", cmd)
        idx = cmd.index("-s")
        self.assertEqual(cmd[idx + 1], "500x1000")

    def test_cli_parser_scrcpy_flags(self):
        parser = build_parser()
        args = parser.parse_args(
            [
                "--no-audio",
                "-m",
                "1024",
                "--max-fps",
                "60",
                "--always-on-top",
                "--fullscreen",
                "--pointer-mode",
                "absolute",
            ]
        )
        self.assertTrue(args.no_audio)
        self.assertEqual(args.max_size, "1024")
        self.assertEqual(args.max_fps, 60)
        self.assertTrue(args.always_on_top)
        self.assertTrue(args.fullscreen)
        self.assertEqual(args.pointer_mode, "absolute")

    def test_cli_parser_subcommands(self):
        parser = build_parser()
        args_flash = parser.parse_args(["flash", "--mode", "mouse", "--no-lib"])
        self.assertEqual(args_flash.subcommand, "flash")
        self.assertEqual(args_flash.mode, "mouse")
        self.assertTrue(args_flash.no_lib)

        args_mcp = parser.parse_args(["mcp"])
        self.assertEqual(args_mcp.subcommand, "mcp")

    def test_cli_parser_one_shot_commands(self):
        parser = build_parser()

        tap = parser.parse_args(["tap", "207", "448"])
        self.assertEqual((tap.subcommand, tap.x, tap.y), ("tap", 207.0, 448.0))

        swipe = parser.parse_args(["swipe", "1", "2", "3", "4", "--ms", "200"])
        self.assertEqual(swipe.ms, 200)

        typed = parser.parse_args(["type", "hallo world"])
        self.assertEqual(typed.text, "hallo world")

        key = parser.parse_args(["key", "h", "--mods", "cmd,shift"])
        self.assertEqual(key.mods, "cmd,shift")

        press = parser.parse_args(["press", "home"])
        self.assertEqual(press.action, "home")

        zoom_in = parser.parse_args(["zoom", "--in"])
        self.assertTrue(zoom_in.zoom_in)

        scroll = parser.parse_args(["scroll", "-5"])
        self.assertEqual(scroll.dy, -5)

        doctor = parser.parse_args(["doctor"])
        self.assertEqual(doctor.subcommand, "doctor")

        selftest = parser.parse_args(["selftest"])
        self.assertEqual(selftest.subcommand, "selftest")

    def test_mcp_tool_schemas(self):
        names = {t["name"] for t in TOOLS}
        expected = {
            "phone_status",
            "phone_tap",
            "phone_swipe",
            "phone_zoom",
            "phone_type",
            "phone_key",
            "phone_consumer",
            "phone_home_gesture",
            "phone_scroll",
            "phone_panic",
            "phone_calibration",
            "phone_move",
            "phone_home",
            "phone_look",
            "phone_flick",
            "phone_calibrate",
            "phone_rectangle",
        }
        self.assertTrue(expected.issubset(names))
        self.assertEqual(CONSUMER_ACTIONS["home"], 0x0040)
        self.assertEqual(CONSUMER_ACTIONS["volume_up"], 0x00E9)

    def test_vk_to_hid_mapping(self):
        self.assertEqual(VK_TO_HID[0x41], 0x04)  # 'A'
        self.assertEqual(VK_TO_HID[0x5A], 0x1D)  # 'Z'
        self.assertEqual(VK_TO_HID[0x0D], 0x28)  # Enter
        self.assertEqual(VK_TO_HID[0x20], 0x2C)  # Space

    def test_build_firmware_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_zip = Path(tmp) / "phonehands-circuitpython-bundle.zip"
            res = build_firmware_bundle(out_zip)
            self.assertTrue(res.is_file())
            with zipfile.ZipFile(res, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("boot.py", names)
                self.assertIn("code.py", names)
                self.assertIn("settings.toml", names)
                self.assertTrue(any(n.startswith("lib/adafruit_ble/") for n in names))
                self.assertTrue(any(n.startswith("lib/adafruit_hid/") for n in names))

    def test_calibration_is_seeded_from_repo_copy_once(self):
        """A calibration measured before the paths were unified must not be lost."""
        from phonehands import board as ph_board

        with tempfile.TemporaryDirectory() as tmp:
            legacy = Path(tmp) / "bridge" / "calib.json"
            legacy.parent.mkdir(parents=True)
            legacy.write_text(
                json.dumps({"x_scale": 0.37862, "pointer_mode": "absolute"}), encoding="utf-8"
            )
            canonical = Path(tmp) / "config" / "calib.json"

            original_legacy = ph_board.LEGACY_CALIB
            ph_board.LEGACY_CALIB = str(legacy)
            try:
                loaded = ph_board.load_calib(str(canonical))
                self.assertEqual(loaded["x_scale"], 0.37862)
                self.assertEqual(loaded["pointer_mode"], "absolute")
                self.assertTrue(canonical.is_file(), "canonical calibration was not created")

                # A later save must go to the canonical file, not back to the repo.
                loaded["x_scale"] = 0.5
                ph_board.save_calib(loaded, str(canonical))
                self.assertEqual(ph_board.load_calib(str(canonical))["x_scale"], 0.5)
                self.assertEqual(
                    json.loads(legacy.read_text(encoding="utf-8"))["x_scale"], 0.37862
                )
            finally:
                ph_board.LEGACY_CALIB = original_legacy

    def test_calibration_defaults_when_nothing_exists(self):
        from phonehands import board as ph_board

        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope" / "calib.json"
            original_legacy = ph_board.LEGACY_CALIB
            ph_board.LEGACY_CALIB = str(Path(tmp) / "also-missing.json")
            try:
                loaded = ph_board.load_calib(str(missing))
                self.assertEqual(loaded["pointer_mode"], "relative")
                self.assertIsNone(loaded["x_scale"])
            finally:
                ph_board.LEGACY_CALIB = original_legacy


if __name__ == "__main__":
    unittest.main()
